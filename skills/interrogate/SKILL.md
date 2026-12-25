---
name: interrogate
description: "Adversarial multi-reviewer pass on a diff: independent reviewers on the current host's model, one with an open brief and one guided by the rubric and code-quality lens, and the lead returns one verdict sorted into Act on, Questions for a person, Consider, Noted, and Dismissed. Use before calling a risky change done, or when asked to interrogate, stress-test, or skeptically review a branch. Never applies changes."
---

# interrogate

Independent reviewers try to break the change. The lead turns their findings into one
verdict. The deliverable is the verdict; nothing is applied automatically.

Run it early, on the draft and before QA. A repository's required independent-review check is
a later gate in `skills/pr-to-merge/SKILL.md`, and neither stands in for the other.

## Reviewers

| Host | Reviewer | How |
|---|---|---|
| Claude Code | the `reviewer` agent (opus) | dispatch all reviewers in one message, in parallel |
| Codex | the configured model | one independent read-only lane per reviewer, in parallel |
| OpenCode | the configured model | one reviewer at a time in the thread, the open one first so the rubric does not steer it; record `independence: reduced` |

Codex lanes follow the host adapter's lane rule in `skills/vistack/SKILL.md`. There is no
per-reviewer model list. Every reviewer is read-only.

Use two reviewers with different briefs, because a checklist handed to everyone makes every
reviewer follow the list instead of the change:

- **Open:** the intent, the diff, and the shared rules. It decides what matters.
- **Guided:** the same, plus the rubric, the code-quality lens, and the repository's review
  policy.

Add a third, open, when the change touches auth, money, a data migration, or concurrency, or
when the user asks for more. If a reviewer cannot start, run the rest and name the dropout
and its brief; never block the verdict on it.

## Step 1. Scope

Take what the user points at: files, a diff, or a PR. On a branch with no pointer, review the
full changeset against the base branch recorded in the run state, or the repository default.
Package the diff with the context files a reviewer needs to understand it — callers, types,
and tests the change depends on. When checks have run on the reviewed head, save their
results too (`gh pr checks <pr> --json name,bucket,link`), so no reviewer reruns a suite. On a
branch with no PR, skip the command and give the reviewers `none ran on this head`.

## Step 2. State the intent

Write one paragraph from the user's request, the ticket, the PR description, the commits, and
the code. If the intent is unclear in a way that changes what "correct" means, that is FENCE
2: state the two readings. Otherwise proceed.

## Step 3. Dispatch

Fill `skills/interrogate/references/reviewer-prompt.md` once per brief, as its top says. The
guided copy also takes `skills/interrogate/references/rubric.md`,
`skills/interrogate/references/code-quality-review.md`, and the review policy, with the
absolute plugin root in place of `{PLUGIN_ROOT}`. Neither reviewer is told what the other got
or found. No personas.

The review policy is the `REVIEW.md` on the repository's default branch
(`git show origin/<default>:REVIEW.md`), never the copy on the branch under review or on a
stack's base, because the author can edit both. When there is none, say so in the verdict and
go on.

## Step 4. Synthesize

1. Parse every finding and question.
2. Merge duplicates that describe one issue in different words; keep which reviewers raised
   it.
3. Mark consensus: a finding raised independently by two or more reviewers, and whether their
   briefs differed.
4. Keep lone findings; weigh them, do not drop them.
5. Note disagreements, where one reviewer flags what another explicitly clears.

## Step 5. Lead judgment

Read `skills/interrogate/references/lead-judgment.md`. The lead is a pragmatic senior
engineer, not an aggregator. Trace every correctness claim to a call site before accepting
it (`evidence-over-inference`). Sort each finding and question into one bucket:

- **Act on** — a finding that blocks, as What blocks in that file defines it.
- **Questions for a person** — a product, scope, or architecture call that the code, the
  ticket, and the docs do not settle. Give the evidence and what each answer changes. It
  blocks until the PR answers it.
- **Consider** — legitimate and does not block; the cost of fixing it now is open. The user
  decides.
- **Noted** — valid and not actionable now.
- **Dismissed** — wrong, a preference, or missing context. One line of why.

## Output

```
### Intent
> <the paragraph from step 2>

### Reviewers
- Reviewer A: <host model>, open, <n> findings
- Reviewer B: <host model>, guided, <n> findings
- Review policy: <REVIEW.md at the default branch's SHA, or none>

### Reviewed revision
<head SHA the diff was taken at>

### Act on
<finding — raised by — why it matters — the file:line>

### Questions for a person
<question — raised by — the evidence — what each answer changes>

### Consider
<finding — raised by — the tradeoff>

### Noted
<brief list, with the money paths a reviewer traced>

### Earlier round
<a later round only: each earlier item — fixed, answered, or still open — the file:line>

### Dismissed
<finding — why>

### Agreement map
<where reviewers agreed, where they split, and what that says>
```

Record one ledger row, `decision: interrogated`, with the verdict path and the head SHA as
evidence. An `Act on` item goes back to the owning slice with its evidence, and a question for
a person goes to the operator. The verdict never edits code, opens a PR, or posts a review;
those stay with the owning role.

## After a push

The verdict covers its reviewed revision and no later commit. A new round reviews what changed
since that head, with the callers and consumers it touches, and how each earlier `Act on` item
and question was handled. One still open stays in its bucket, so the next round sees it.
Leave out files that came in with a merge of the base. Review the whole diff instead when the
earlier head is unknown or is not an ancestor of the new one, because then there is no range
to compare.

When the earlier verdict had no `Act on` item and no open question, the new round raises no new
optional suggestions. The change was already fit to merge, and new ones would only hold it
open.
