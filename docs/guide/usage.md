# Playbook: usage

Use this checklist to start, steer, or resume a run on Claude Code or Codex. For help with
one step, run `/vistack:vistack usage: <topic>` or `$vistack:vistack usage: <topic>`.

## Steps

1. [Write the request](#write-the-request). Name the work, a completion check, and the
   behaviour to preserve. For unattended work, record the permissions and when to stop.
2. Start the run with `/vistack:vistack <request>` in Claude Code or
   `$vistack:vistack <request>` in Codex. Check that the selected playbook and finish
   condition match what you asked for.
3. [Steer the open run](#sticky-mode) with follow-up instructions. If a second opinion
   would help, [ask the other coding agent](#ask-the-other-coding-agent) a specific question.
4. Check the finish condition against the [run report](#reports-and-pages) or the evidence
   in the thread. Pick up a paused or interrupted run with the [resume steps](#resuming).

## Write the request

```
/vistack:vistack <what you observed or want>. Done means <checkable condition>.
Keep <behaviour that must not change>.
```

Three parts, and each one does a job:

| Part | What it decides |
|---|---|
| what you observed or want | which playbook matches |
| `Done means …` | when the run stops, and what the health check measures against |
| `Keep …` | what a regression is, so the QA scenarios have something to protect |

Leave out the finish condition and viStack will ask for it before starting an autonomous
run. That is the one question it blocks on, because everything after is measured against it.

For a run you will review later, include the permission boundary and escape hatch:

```text
/vistack:vistack I am going to bed. Migrate every caller to the new parser in an isolated worktree.
Done means zero old callers, all parser fixtures pass, and the old API is deleted.
Keep parser output unchanged. Commit and push branches, but do not merge.
If the blocker loop cannot resolve a problem, stop with the full attempt dossier.
```

That request matches `overnight`. The run checks the predicate, makes one evidence-backed
change, verifies it, records one ledger row, and repeats. It ends when its PRs are ready to
merge, or at one of the four fences. A PR that waits on a named person keeps the run open
until that person acts, unless the host cannot wake it
(`skills/coordinate/SKILL.md`, Exit).

## Take a PR to merge

A run that ships a PR opens it as a draft, then carries it through QA, reviewers, comment
rounds and approvals to ready to merge. For a branch or an open PR of your own, ask:

```text
/vistack:vistack take my PR <url> to merge
/vistack:vistack address the review comments on my PR <url>
```

To take a PR to merge or mark it ready, a PR link works in place of "my PR". A request such as
"address the review comments on <url>" is read by the main session first. A PR that is not
yours is not carried; the run offers a review instead.

A request to ship with a known refusal or condition, such as "not yet", "unless" or "until", is
also read by the main session first, and no decision model can turn it into `pr-stack`. No word
list catches every phrasing, so the surest way to hold a PR is `keep it a draft`.

A request for one gate, such as the second, runs that gate and what it depends on, then
reports. A comment round covers review threads, conversation comments and review summaries.
`keep it a draft` and `ask before replying` limit what the run does under your
account. After you merge, say "PR merged" to start the production check, the ticket and
requester updates, and worktree cleanup. The permissions and gates are in
[`pr-to-merge`](../../skills/pr-to-merge/SKILL.md).

## Bare-name aliases (Claude Code)

Claude Code lists plugin skills only as `/vistack:<name>`. A bare `/<name>` reaches a viStack
skill only when nothing else claims the name: `/run` is Claude Code's bundled skill, and another
installed plugin can ship `/qa-video`. An alias makes each bare name, such as `/qa-video` or
`/review-pr`, always run viStack:

```
/vistack:aliases install
```

It writes `~/.claude/skills/<name>/SKILL.md` for every viStack skill and command, each one
handing off to `/vistack:<name>`, which keeps working. `/vistack:aliases` with no argument
shows what is installed, and `/vistack:aliases uninstall` removes only the aliases it wrote.

- Claude Code's own command and skill names are skipped: `/run` replaces Claude Code's bundled
  `/run` only after `/vistack:aliases install --replace run`, and `/advisor` stays the built-in
  command. Other plugins' names are not checked, and the alias takes the bare name from them.
- A name used by a skill or command in the `.claude/` of the current directory or a parent is
  not written, because a personal skill would hide it; an alias already installed stays. A
  skill or command of your own with that name is never touched.
- `--replace`, `--skip`, and `--clear` persist, so a later plain `install` keeps your choices.
- Rerun `/vistack:aliases install` after every plugin update. An alias for a skill that blocks
  model invocation, such as `/improve`, reads the skill by the plugin's absolute path.
- Codex is unchanged: invoke `$vistack:<name>`.

## Choosing the main session model

The main session model is chosen when you launch Claude Code, for example
`claude --model sonnet`; `--model` takes an alias such as `opus`, `sonnet`, or `fable`, or a
full model name. The Agent tree defaults (`skills/vistack/references/agent-tree.md`) assume an
Opus main session and describe what the coordinator should delegate. A Sonnet main session
changes cost, not the delegation rules, and nothing in agent frontmatter needs editing. Advisor
selection is a separate launch setting: `--advisor`, which `claude --help` does not list, or
`advisorModel` ([Advisor setup](#advisor-setup)).

## Advisor setup

The advisor reviews at three checkpoints (`skills/advisor/SKILL.md`). Set
`"advisorModel": "opus"` in `~/.claude/settings.json`, or run `/advisor opus`.

- The advisor needs the Anthropic API and a main model it ranks at or above. An Opus 5.5 main
  session accepts Fable, or Opus 5 and later, so the Opus 5.5 advisor pairs with it. A Fable
  main session accepts only a Fable advisor.
- Every subagent here runs Haiku, Sonnet, or Opus, and each accepts that advisor. Subagents
  inherit the advisor and apply the same pairing check.
- `DISABLE_TELEMETRY`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, and
  `DISABLE_ERROR_REPORTING` stop feature-flag fetching and keep the advisor off.

## Ask the other coding agent

During a run, say “Ask Claude to check this diagnosis” from Codex or “Ask Codex to compare
these options” from Claude Code. The coordinator sends the question and relevant context to a
fresh turn and reads the reply automatically. Both directions use the installed, signed-in
CLIs. [Consultation workflow](../../skills/coordinate/references/peer-consultation.md)

## Sticky mode

Once `/vistack:vistack` has run, the session is in viStack mode.

- **Follow-up turns stay in the mode.** Answer a question, add a constraint, ask for a
  change — it continues the open playbook at its next unchecked step. No re-invocation.
- **`new task` forces a fresh playbook match.** It discards the open playbook and starts at
  the principles index again.
- **A request for a report or chart mid-run** renders it and returns to the open
  playbook at the step it was on. The run does not re-match.
- **`stop` or `pause`** runs `pause-safely`: commits and pushes every worktree, releases
  shared claims, writes the final state, and hands back the resume command.
- A completed playbook does not exit the mode. It leaves it idle, waiting for `new task`.

## What happens after you send it

1. The principles index is read. Always first, always unconditionally. Your request is then
   rewritten for accuracy for the agents and the advisor; matching uses your original words,
   and anything you did not state is marked missing, never filled in.
2. One playbook is matched, and its steps are copied into the task list **verbatim** — not
   paraphrased, not reordered, not merged. A step that will not be run stays visible and
   marked skipped, with the reason in the ledger.
3. The finish condition is stated in checkable terms.
4. Work is sliced, a conflict matrix decides what runs in parallel, and one agent per slice
   runs in its own worktree. The main session never writes code: every write goes to the
   agent that owns it, mechanical or complex by tier. The levels and the job-to-role map
   live in `skills/vistack/references/agent-tree.md`.
5. Each finished slice raises its draft PR immediately.
6. QA runs in a background lane against each PR's own preview, one lane per PR head, while
   other work continues. A pass needs a screenshot, and every browser scenario is also
   recorded as a video tied to its assertion points.
7. A Haiku health check audits each diff against the acceptance criteria.
8. It carries each PR to ready to merge and stops there. **It never merges.** `maintenance`,
   `crash-hunt` and `improve` PRs stay drafts. The first two get reviewers; an `improve`
   draft requests nobody.

Between phase boundaries it runs. No confirmations, no progress narration, no status
questions — except at the four fences.

## What happens to your prompt

```mermaid
flowchart TD
    A[Your prompt] --> B[vistack]
    B --> C[Read the Principles section]
    C --> P[Enhance the prompt for agents and the advisor]
    P --> D{Match the task on the original prompt}
    D -->|Read-only question| E[Investigation]
    D -->|Defect| F[Bug fix]
    D -->|New behavior| G[Feature]
    D -->|Structure only| H[Refactoring]
    D -->|Measured slowness| I[Perf issue]
    D -->|Large work or no match| J[Multi-phase plan]
    D -->|Going to bed or run until done| K[Overnight]
    D -->|Independent PR queue| L[Autopilot full]
    E --> M[Verify and report]
    F --> M
    G --> M
    H --> M
    I --> M
    J --> M
    K --> M
    L --> M
```

The diagram shows the common routes. The full route set includes intake, design
implementation, blocker recovery, PR stacks, QA verification, session pickup, safe pause,
babysitting, worktree cleanup, skill authoring, agent design, preference capture, mistake
correction (`improve`), and `html-report`. A request to review someone else's PR by URL runs
`review-pr`, which posts one comment-only review, leaves it pending for you to submit, or
returns the feedback without posting, and never approves.

## Questions, handoffs, and comments

These run on their own or mid-run, and return to the open playbook when one exists:

```text
/vistack:understanding how does checkout reserve seats?
/vistack:understanding why does the refund window skip weekends?
/vistack:understanding teach me how the event bus retries
/vistack:understanding recall what did we decide about the cart cache?
/vistack:understanding grill my plan to split the cart service
/vistack:understanding-with-docs glossary
/vistack:understanding-with-docs grill the refund flow
/vistack:handoff finish the review fixes on the cart branch
/vistack:handoff pickup
/vistack:pruning-comments
```

`understanding` answers in the thread from code, history, and past sessions
(`skills/understanding/SKILL.md`); a question that needs a recommendation report is
`investigation`. `handoff` writes or resumes a handoff document under
`~/.claude/handoff-documents/` (`skills/handoff/SKILL.md`). `pruning-comments` removes the
comments a diff added outside the allowed cases (`skills/pruning-comments/SKILL.md`). On
Codex the same skills run as `$vistack:understanding`, `$vistack:understanding-with-docs`,
`$vistack:handoff`, and `$vistack:pruning-comments`.

`understanding grill` interviews you about a plan in rounds of numbered questions, each with
a recommended answer, until no branch is open and you confirm the shared understanding. It
stays read-only. `understanding-with-docs` is the version that writes: it records the
project's terms in a `GLOSSARY.md` (or a `GLOSSARY-MAP.md` with one glossary per context) and
offers an ADR under `docs/adr/` for a hard-to-reverse decision
(`skills/understanding-with-docs/SKILL.md`). A repository that already keeps a glossary or
ADRs under another name keeps its own files.
Every viStack run checks for the glossary at setup and names it in each brief, and one slice
updates it when the work adds, renames, or retires a term. A run with no glossary creates
none and suggests `/vistack:understanding-with-docs glossary` in its report.

## Reports and pages

Ask for the page you want and viStack renders it:

```text
/vistack:vistack make an HTML timeline of the login incident
/vistack:vistack show the auth architecture as a diagram
```

What comes back is one self-contained HTML page at `<state-root>/reports/`. It is a local file.
On Claude Code it is also published as a private artifact only when you ask. A run with more
than one slice, or any unattended run, ends with a run report the same way, so the first thing
to open after an overnight run is a page, not the ledger. "Explain how X works" with a
recommendation stays `investigation`; a plain question runs `understanding`. Either answer may
also render as a page. The contract is `skills/html-report/SKILL.md`.

## Your own activity

```text
/vistack:user-performance
/vistack:user-performance last 30 days folder --realm github.com/example-org
/vistack:user-performance last full week org example-org
```

`user-performance` reports your own commits, pull requests, reviews, comments, and issues
for a period as one page of tiles and pie, bar, and line charts, with the trend against the
periods before (`skills/user-performance/SKILL.md`). With no period named it asks once, and
with no answer it reports the last 7 days. It reads only repositories inside the realm,
which comes from `--realm` or your checkout's origin, and on Codex it runs as
`$vistack:user-performance`.

## The four fences

Control comes back to you in exactly these cases, and nowhere else:

1. A blocker unresolved after the loop — arrives as a dossier, not a question.
2. Ambiguity that changes acceptance criteria or a public contract.
3. An irreversible action: force-push to a shared branch, history rewrite, shared-env
   migration, secret rotation, production deploy or write, dependency major bump, merging a PR.
   Merging the base branch into the run's own PR branch is not one.
4. Credentials missing, expired, or about to be written to a tracked file, or a production key
   that would have to be created.

## Where a run's state lives

| Thing | Path |
|---|---|
| State file | Claude `.claude/state/<slug>.json`; Codex `.codex/vistack/state/<slug>.json` |
| Decision ledger | The matching state root with `.tsv` extension |
| Worktrees, one per slice | Claude `.claude/worktrees/<slug>-<slice>`; Codex `.codex/vistack/worktrees/<slug>-<slice>` |
| Run status for people | the `Engineering work — status` comment on the issue: slice, branch, PR, phase |

## Resuming

**The session is still alive** → attach through the host's coordinator-session operation:

```
<host attach command> <coordinator-session-id>
```

The id is `coordinator_session_id` in the state file, and a paused run tells you the resume
command in the thread. Neither goes on the issue. Attach to the coordinator, not to an
implementer. An implementer gives you one slice. The coordinator gives you the run.

**The session is gone** → reconstruct from disk:

```
/vistack:vistack session-pickup <slug>
```

It reads the host's state file and ledger, reconciles them against `git worktree list`,
`git branch -a`, `gh pr view` and `gh issue view`, writes down every divergence as a
`reconciled` ledger row, prunes the worktrees no longer needed, upserts the status comment,
and resumes at the earliest unfinished phase.

The state file records intent and the ledger records what happened. After a crash they
disagree, and reconciliation is the step that decides which is true. Column semantics:
[`ledger-format.md`](ledger-format.md).

## Reviewing another author's PR

`review-pr` reads a checkout its author controls, so these guards apply:

- Before any reviewer reads the checkout, its instruction files (`CLAUDE.md`, `AGENTS.md`,
  `.claude/`, `.codex/` and the like) are renamed to `<name>.untrusted`, so they do not load
  as instructions.
- Symbolic links that lead outside the checkout or into its `.git`, or that do not resolve, are
  removed.
- The posting script refuses text that holds a secret in a known token format (exit 2). That
  check is not proof that no secret gets posted. A review comment with a likely secret is
  withheld and the rest is posted. Nothing is posted when the review body itself is refused,
  when no comment is left, or when the rest is refused too. A reply with a likely secret is not
  posted.

## Invoking a principle

Any indexed principle is invocable by name. A reply that invokes one must name **the
decision the principle changed**. Restating the name is not invoking it. See
`skills/vistack/principles/index.md`.

## Related

- Mistakes that cost the most: `common-mistakes.md`
- Ledger column semantics: `ledger-format.md`
- Overnight handoff: `overnight.md`
- How much design a change deserves: `design.md`
