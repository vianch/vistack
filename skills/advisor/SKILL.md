---
name: advisor
description: "Consult the advisor at the three moments that change a run's outcome — before committing to a large plan, when the same error comes back, and before calling a long task done. Use at those checkpoints only; routine turns stay silent."
---

# advisor

The owning role writes the code; the main session plans, dispatches, and verifies; the
advisor reviews, at three checkpoints only. The advisor never edits a file. The main session
acts on each point, through the owning role when it needs a write, or rebuts it with
evidence.

## The three checkpoints

| Checkpoint | Trigger | The question |
|---|---|---|
| `plan` | A plan with more than one slice, a cross-boundary fix, or an unattended run is about to dispatch | Is this the right approach, and what is it blind to? |
| `repeat` | The same error text returns after a change meant to fix it — the second identical result | Am I digging in the wrong place? |
| `done` | A multi-step or unattended run is about to go ready for review, or be reported done, whichever comes first | What did I miss? |

The `plan` consultation includes a blind-spot pass with three questions: what the plan
relies on but never wrote down (the unknown knowns), what it has not considered (the unknown
unknowns), and which parts are most likely to change. Settle the answers before dispatch,
because a spec change that costs a sentence now costs a re-cut slice later. Put the plan's
detail where change is most likely.

Which file, which tool, which tier, and retry or stop are forks, not checkpoints. Forks go to
the decision layer (`skills/laya-decision/SKILL.md`) and, when split, to the main session.
They never reach the advisor.

## Conviction

Every consultation, at any checkpoint, also asks this, word for word:

> For each recommendation, state your conviction: `high`, `medium`, or `low`. High means you
> checked the evidence yourself and would stake the whole run on it. Name the strongest reason
> you could be wrong and the one check that would change your mind. If it is not high, say what
> would make it high.

A `high` with no `file:line`, command output, or artifact behind it counts as `medium`, because
a model can be sure and wrong.

## How to consult

Use `skills/prompt-enhancer/SKILL.md` when the checkpoint question or fallback dossier
needs restructuring. Keep the original beside any rewritten text.

1. **Claude Code with the advisor tool on.** Name the checkpoint and ask its question and
   the conviction question over the enhanced request, with the original beside it. The
   advisor already reads the full transcript, every tool call included. Do not paste it.
2. **Advisor tool off** — `CLAUDE_CODE_DISABLE_ADVISOR_TOOL`, a non-Anthropic provider, a
   rejected pairing. Dispatch the `advisor` agent with a dossier: the checkpoint, the
   conviction question, the finish predicate, the plan or the error with its attempt log,
   the diff summary, and the evidence paths. A `done` dossier also carries the run report
   path when one exists. Keep every evidence path in the dossier. The agent sees only the
   dossier, so a missing part is a blind spot.
3. **Codex.** Mark the checkpoint `step-skipped` with the host reason; the enhancer pass
   before it is skipped in the same row. Adopting the advisor role in the same thread is not
   an independent review.
4. **Neither available.** Record `advisor-unavailable` and continue. A missing advisor is
   never a fence.

Setup is in `docs/guide/usage.md` (Advisor setup), with the variables that keep the advisor off
(`DISABLE_TELEMETRY`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, `DISABLE_ERROR_REPORTING`).

## Applying the advice

- Act on each point, or rebut it with evidence: a failing command, a `file:line`, an
  artifact. Advice the evidence contradicts is surfaced, not followed.
- When a `medium` or `low` point drives a step that is costly to undo, run its named check
  before that step. High conviction never replaces evidence or a fence answer.
- Advice that changes acceptance criteria or a public contract is FENCE 2. Advice to take an
  irreversible action is FENCE 3. The advisor cannot authorize either.
- Consult once per checkpoint occurrence. A second `repeat` on the same error means the loop
  has stopped learning: finish the unblock budget or escalate with the dossier.

## Record

One ledger row per consultation: `decision: advisor-consulted`, `reason` the checkpoint
(`plan`, `repeat`, or `done`), `evidence` a pointer to what was reviewed, and `result: ok`
when the advice was applied or `skipped` when evidence rebutted it. When no advisor ran,
write `decision: advisor-unavailable` with `result: skipped`.
