# Design before you write code

One attempt at a hard design locks in the first shape the model thought of. `architect`
settles types and boundaries before implementation by having independent runners sketch
competing designs and synthesizing the best one. `interrogate` has independent reviewers try
to break the result. `swarm` covers slices or races when the job is coverage, not synthesis.

Runners and reviewers use opus on Claude Code and inherit the configured model on Codex.

## Settle the shape with `architect`

```text
/vistack:architect design the import pipeline before writing any code. I care most about
how callers use it.
```

On Codex, use `$vistack:architect`. [`architect`](../../skills/architect/SKILL.md) grounds
itself first: an `analyst` impact map over the code the design touches, plus a history pass
when the design moves ownership or layers. Then independent runners each produce a design
package — the caller's usage first, then types, signatures, and a module map. The skill
screens every candidate against the [design red flags](../../skills/architect/references/design-red-flags.md),
picks a base, grafts the best parts of the others, and writes the
[rationale](../../skills/architect/references/rationale-template.md).

By default it continues from the synthesized design into implementation. To see the design
first, say so:

```text
/vistack:architect with checkpoint. Stop and show me before implementing.
```

### How the candidates are compared

```mermaid
flowchart LR
    A[One brief] --> B[Runner 1]
    A --> C[Runner 2]
    A --> D[Runner N]
    B --> E[Screen red flags]
    C --> E
    D --> E
    E --> F[Pick a base]
    F --> G[Graft the best parts]
    G --> H[Verify]
```

The default is two structurally distinct candidates. Ask for more when the decision is
expensive to reverse:

```text
/vistack:architect this, 3 candidates. The cache key format is expensive to change later.
```

The lead reads every candidate end to end before picking. A read-only judge scores them
against the brief's rubric in parallel; because the judge shares the runners' model family,
its verdict is an input to the pick, not the pick.

## Cover slices and races with `swarm`

```text
/vistack:swarm check every package under packages/ against its test command. One lane per
package. One report.
```

[`swarm`](../../skills/swarm/SKILL.md) fans lanes across independent slices, coverage
matrices, or declared race arms, and returns `PASS`, `ISSUES`, or `BLOCKED` per lane. Use it
when parallelism buys coverage. Use `architect` when every runner should attempt the same
design and the best parts should be merged.

## Break it with `interrogate`

```text
/vistack:interrogate the whole branch, skeptically. No nitpicks unless it is a real bug or
regression.
```

[`interrogate`](../../skills/interrogate/SKILL.md) sends the diff and the intent to two
independent reviewers. One decides for itself what matters. The other also gets the rubric,
the code-quality lens, and the `REVIEW.md` on the repository's default branch. A third joins
for auth, money, a data migration, or concurrency, or when you ask. The lead sorts every
finding into `Act on`, `Questions for a person`, `Consider`, `Noted`, and `Dismissed`, gives a
reason for each dismissal, and applies nothing. `Act on` and an open question hold the merge;
the rest does not. Read the dismissals too: the lead is a pragmatic senior engineer, not an
oracle, and you can overrule it.

The reviewers share one model family but not one brief, so a finding both raise is strong
signal, and silence is weak signal. An empty review does not prove the change works; the QA
contract and the health check still decide that. After a push, a new round reviews only what
changed and how the earlier findings were handled.

## How much design does a task deserve?

Most changes need none of this.

| Change | Use |
|---|---|
| A small, finished change you are unsure about | `interrogate` |
| A change that crosses function boundaries or moves ownership | `architect` |
| A standalone decision where independent attempts help — naming, a format, an algorithm | `architect` with a one-file brief |
| A coverage matrix, parallel checks, or a race with declared arms | `swarm` |
| A contested design that is expensive to reverse | `architect`, then `interrogate` before done |

The `feature`, `refactor`, and `multi-phase-plan` playbooks already apply this ladder: a
boundary-crossing change runs `architect` at its architecture step. Reach for the skills
directly when you want more or less scrutiny than the default.

These are separate from the advisor. The advisor reads the whole session and speaks at three
moments (`skills/advisor/SKILL.md`). `architect` and `interrogate` are deliberate passes you
or the playbook ask for; neither replaces the other.

## Hosts

| | Claude Code | Codex | OpenCode |
|---|---|---|---|
| Invoke | `/vistack:architect`, `/vistack:interrogate` | `$vistack:architect`, `$vistack:interrogate` | ask for the skill by name |
| Runners and reviewers | `design-runner` and `reviewer` agents on opus, dispatched in parallel | independent lanes with the configured model, reviewers read-only | the current model, one at a time in the thread |
| Independence | fresh context per agent | fresh process per runner or reviewer | reduced — recorded in the ledger |

## Patterns considered

Outside multi-agent patterns, set against what viStack already does. A verdict of `keep`
means the existing home covers it, `adapt` means it was folded in, `discard` means it adds
nothing here.

| Pattern | What viStack does | Verdict | Home |
|---|---|---|---|
| Chain of steps | Playbooks name the steps; the coordinator runs them | keep | `skills/vistack/playbooks/`, `skills/coordinate/SKILL.md` |
| Supervisor: check each worker result, send failures back with a reason | `defect-routed` and `tier-mismatch` rows, plus the health check | keep | `skills/coordinate/SKILL.md` |
| Debate: two opposed advocates and a judge, for launch-or-wait decisions | Not present. `architect` runs independent candidates from the same brief and synthesizes them, which is not adversarial. Noted gap; adopt only if the operator asks | keep as is | `skills/architect/SKILL.md` |
| Shared memory of facts, decisions, open questions | Ledger and state file, plus the Decisions and Open questions a worker report adds when it has any | adapt | `skills/coordinate/SKILL.md`, `skills/coordinate/references/state-file.md` |
| Chief, Lead, Builder, Reviewer roles | Coordinator, planner, implementer, reviewer and health check | discard | `skills/vistack/references/agent-tree.md` |
| Delegation template: task, owner, context, done means, risks, next check-in | The slice fields of the brief rule | discard | `skills/coordinate/SKILL.md` (Dispatch rules) |
| Prompt review loop: draft, restate, clarify, constrain, test, revise | `prompt-enhancer` restates, `interrogate` reviews, `prove-it-works` tests, `improve` revises. Examples only for open sets | keep | `skills/prompt-enhancer/SKILL.md`, `skills/improve/SKILL.md` |
| A pasted placeholder-only workflow-adaptation XML prompt | Sends nothing anywhere, repeats the playbooks, `evidence-over-inference`, and the ledger, and names commands (`/create-verification-skill`, `/maintain-verification-skill`) that do not exist here | discard | `skills/vistack/principles/index.md` |
| Verification skill: launch, doctor, drive, evidence, cleanup | `qa-verify` and the `qa-video` doctor. No local-process launch exists, so no cleanup rule is added | keep | `skills/qa-verify/SKILL.md`, `skills/qa-video/SKILL.md` |
| Cheap main model, a swarm of small workers, a strong advisor | Not adopted by default. The Agent tree, agent frontmatter, and `laya/model_selection.py` are one design; a different main model is a launch choice, see `usage.md` | discard | `skills/vistack/references/agent-tree.md`, `docs/guide/usage.md` |
