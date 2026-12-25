# Common mistakes

The five that cost the most, then the rest. Each one is a real failure mode, not a style
preference.

## Do not enumerate skills instead of stating a goal

❌ "Run `slice-plan`, then `coordinate`, then `qa-verify`."
✅ "The Loader spinner is inconsistent across the app. Done means one `Spinner` primitive with
the two Loader call sites using it, suite green. Keep every existing Loader consumer's
visual output."

Naming skills is how you get the wrong playbook. The router matches on the *work*: a goal
plus a finish condition plus what must not change. A list of skills tells it nothing about
any of the three, so it matches on whichever word it recognizes.

The same mistake in the middle of a run looks like "now use `stack-split`". If the diff is
over 500 lines, `pr-author` is already going there.

## Do not start an autonomous run without a checkable finish condition

❌ "Done means the ProgressBar works."
✅ "Done means `ProgressBar` renders at 0%, 50% and 100% in Storybook with the correct
`aria-valuenow`, both `Loader` call sites use it, and the suite is green."

"Works", "is fixed", "looks right", "is better" are not finish conditions. They cannot be
checked, which means the run cannot end and the health check has nothing to measure the
diff against — so it audits against the PR description, which is the thing being audited.

viStack refuses to start an autonomous run without one. That refusal is the feature.

## Do not start an overnight run without an escape hatch

An overnight prompt also states what the agent may do, what remains human-owned, and when to
stop. "Keep going while I sleep" is not enough. A bounded blocker dossier, a credential
fence, and a merge boundary keep a long run from inventing a new goal at 3am.

## Do not let parallel writers share a directory

❌ Two agents, one checkout, "they're editing different files".
✅ One worktree per slice at `.claude/worktrees/<slug>-<slice>`, and the conflict matrix
serializing anything that shares a file.

Agent A writes a file. Agent B's editor writes the version it read before A's write. A's
change is gone — no conflict marker, no failing test, no line in any diff to point at. The
run finishes green having shipped less than it says it shipped.

"Different files" is not the check. The conflict matrix is the check, and it is produced
before any worktree exists. No matrix, no dispatch.

## Do not accept a green build as behavioural evidence

❌ "CI is green, so the feature works."
✅ A screenshot at the assertion point, on that PR's own preview, attached with `gh --attach`
and embedded in the results table. Follow [GitHub attachments](github-attachments.md).

A green build proves the code compiles and the tests that exist pass. Those tests were
written by the same agent that wrote the code, against the same misunderstanding if there
was one. The build cannot prove the behaviour the ticket asked for — that is a different
claim and it needs a different artifact.

Concretely: a pass in the QA table without a screenshot path and hosted image is a fail. Not
a pass with a missing attachment.

## Do not treat a large-sounding task as a multi-day program

❌ "This is a big refactor — phase one is a design document, phase two is a spike…"
✅ Slice it, check the slices are ≤500 lines and independently mergeable, dispatch the first
wave.

A ticket that sounds large is usually four slices, two of which run concurrently and one of
which turns out to be a deletion. The planning ceremony costs more than the work and
produces documents nobody reads while the code moves underneath them.

The inverse is also a mistake: viStack is the wrong tool for a one-line copy change or a
config tweak. The machinery costs tokens. Just make the change.

---

## Also, in descending order of cost

**Editing the installed plugin copy, or syncing over it.** Sessions load
`~/.claude/plugins/marketplaces/vistack`, not the checkout, and drift runs both ways.
Sessions opened in the installed copy edited it on 2026-10-27 (19a0deef, 77587894). On
2026-11-20 the 0.35.0 release existed only there while the checkout read 0.34.1, and the
`rsync --delete` that `scripts/verify.sh` printed as its fix would have erased it. Edit the
checkout, treat an installed version newer than the checkout as work to recover, and sync
with `scripts/sync-installed.sh`.

**Taking a playbook from the request's keywords.** "Unattended" does not make a run
`autopilot-stack`, which needs a groomed ticket, and words inside pasted text do not name
the work. The fork layer returned `autopilot-stack` at 0.9 for three unattended requests
that named no ticket (decisions `dec_bfa0c4d783a443e2`, `dec_e5225e05d640459b`,
`dec_ef23825075634f56`), because its autopilot pattern, now in `laya/routing.py`, matched the
word with no groomed-ticket check. It returned `bug-fix` at 0.856 for a request to create a
skill whose pasted text said "crashes" and "fix it" (`dec_3b0debee39d64d0c`). Check the route's Match-when text in router Step 2 before
taking the pick; the fork's answer is advisory.

**Paraphrasing a playbook step.** The steps are the executable contract. Paraphrasing drops
the clause that mattered — usually the one about evidence. A step that will not be run stays
in the task list, marked skipped, reason in the ledger.

**Batching finished slices.** A finished slice waiting for its siblings is a slice whose
review has not started and whose conflicts are growing. Raise its PR the moment it is done.

**Writing the state file at the end.** The state file exists so a session can die without
taking the run with it. Written at the end, it is absent exactly when it is needed. Write it
on every transition, before the ledger row and before the status comment.

**Appending a second status comment.** Two comments split the truth and the older one starts
lying immediately. Upsert by matching the title line.

**Escalating a blocker as a question.** FENCE 1 arrives as a dossier: every hypothesis, the
one variable each changed, and — the part with actual value — **what the evidence rules
out**. "It's failing, what should I do?" makes the human start from zero.

**Re-running the same blocker attempt with a different value.** That is the same hypothesis.
Three consecutive attempts with identical evidence means the cause is upstream of everything
being changed: abort and escalate, because attempts 4 through 20 produce the same row.

**Loosening a type or skipping a test to get unblocked.** Void attempt. Revert it; the
budget does not move.

**Asking for confirmation mid-phase.** A fence violation in the other direction. It converts
an unattended run into a supervised one and wastes the reason for starting it.

**Treating a monitor flag as a live monitor.** `monitor.status: active` is persisted state,
not proof. Verify the owner and wake mechanism after startup and pickup, and keep one monitor
per run.

**Retrying a lane without a side effect.** A completion notification is not progress. Count
commits, pushes, check changes, captured artifacts, and reports. Reconcile or replace a lane
that reaches its limit without one.

**Citing a principle without naming what it changed.** "Following `subtract-before-you-add`,
I'll keep things clean" is a citation with no content. Name the decision or delete the
sentence.

**Running QA against staging, or another branch's preview.** The env is the preview generated
for *that PR*. Anything else verifies code that is not under review.

**Bypassing a preview that has not finished building.** It lands on the protection wall and
looks exactly like a bad password. Check the build first — this is the most common false
credential failure.

**Polling a lane the host already tracks.** A subagent or background command reports its own
completion, so a short poll only burns turns and context. Wake on the event, keep one slow
heartbeat as a fallback, and poll only state the host cannot see. The cadence is in the
Monitor section of `skills/coordinate/SKILL.md`.

**Pasting file bodies into a brief.** The brief grows, the copy goes stale, and the lane
reads the paste instead of the file. Point at `file:line` and keep the static header first.
The reason is in `skills/guard-the-context-window/SKILL.md`.

**Treating a pre-existing or flaky failure as the slice's own.** The slice then chases a
failure it did not cause, or blocks on one a rerun clears. Classify it with evidence:
fails on head and passes on base, fails on base too, or passes on a rerun of the same SHA.
Only the first blocks. See `skills/prove-it-works/SKILL.md`.

**Acting on a CI result from an older head SHA.** A green check on the previous commit says
nothing about the push that followed. Match the check's SHA to the PR head before calling
anything green or red.

**Handing back a long Markdown report where a page would be read.** A table, a timeline, or
a diagram buried in a wall of text goes unread. Render it as one page through
`skills/html-report/SKILL.md` and link it.

**Treating an unmet approval check as failed CI.** A check that counts approvals can report
`fail` while it waits for them. Name it in `review_gates` so it is not sent to CI triage
([review gates](../../skills/pr-to-merge/SKILL.md#review-gates-are-not-ci)).

**Misspelling the approval check's name.** The real check is then read as CI, so a `pending`
one reads `waiting` and a failed one reads as failing checks (exit 4). Only `details` says
`not found`. Read it before sending the failure to CI triage, and compare the name with the
PR's checks (`skills/coordinate/SKILL.md`, Monitor).

**Calling a PR ready to merge on an old approval.** The host can keep an approval across a
later push. Read the commit it was given on; after a behaviour change, rerun the affected QA
and ask the approver to look again
([late pushes](../../skills/pr-to-merge/SKILL.md#after-a-late-push)).

**Running the final review before the last push.** The push voids it, and the review is paid
for twice.

**Reading a held draft's `merge-ready` phase as ready to merge.** A PR held as a draft ends at
the same phase. Report it as a held draft (`skills/coordinate/SKILL.md`, Exit).

**Waiting on an answer with the long-running watcher.** A reply you owe leaves the thread
unresolved, so the watcher exits at once. Poll at the reviewer interval instead
([waiting on a person](../../skills/pr-to-merge/SKILL.md#waiting-on-a-person)).

**Merging.** viStack stops at ready to merge. Merging a PR is FENCE 3 and it belongs to a
human. Merging the base branch into the run's own PR branch is not fenced.
