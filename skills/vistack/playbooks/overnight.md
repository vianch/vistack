# Playbook: overnight

**Match when the user is stepping away and wants a run to continue.** This is the viStack
version of an autonomous run. It carries one task or a clearly bounded queue to PRs that are
ready to merge, records every decision, and stops at a real fence or the finish predicate. It
never merges.

## Steps

1. State the objective, the checkable finish predicate, the behavior that must not change,
   the permissions granted, and the permissions withheld.
2. State the escape hatch. A genuine blocker goes through `unblock`; an unresolved blocker,
   acceptance ambiguity, irreversible action, or credential problem returns control to the
   user with its dossier.
3. Resolve the host, `<state-root>`, `<worktree-root>`, and one wake mechanism. Choose it by
   the monitor rules in `skills/coordinate/SKILL.md`: the self-paced
   `/loop /vistack:vistack babysit <slug>` on Claude Code, the recurring-task or background
   equivalent on Codex. If no wake mechanism can survive the session, record that
   limitation before starting.
4. Read `skills/vistack/principles/index.md` and the matched execution contract. Record the
   playbook match and the overnight permissions in the ledger.
5. Create or reconcile `<state-root>/<slug>.json` and `<state-root>/<slug>.tsv`. Record the
   objective, finish predicate, unchanged behavior, host, wake mechanism, escape hatch,
   current phase, and last progress time before dispatching work.
6. Establish exactly one live monitor. Verify its owner and wake mechanism. A persisted
   active flag is not proof that a monitor is running.
7. Run the advisor `plan` checkpoint on the slices, tiers, and conflict matrix before
   dispatch (`skills/advisor/SKILL.md`). Apply or rebut each point with evidence.
8. Create one worktree per slice and dispatch only slices allowed by the conflict matrix.
   Every owner receives a complete brief with scope, checks, timebox, forbidden actions, and
   report shape. Start with one pilot when the pilot rule in `skills/coordinate/SKILL.md`
   applies.
9. At every iteration, check the finish predicate, dispatch the smallest evidence-backed
   change to its owner at its tier, verify against the real artifact, and record one ledger
   row. The owner commits only when the predicate moved. Discard a change that did not help.
10. Drain completions without waiting for a human. Route side fixes, review noise, tooling
    failures, and broken skill contracts through the appropriate playbook. Keep unrelated
    fixes in their own branch or PR and return to the original predicate.
11. Treat a lane with no commit, captured artifact, check delta, or report within its
    expected runtime as stalled. Run `unblock` with a distinct hypothesis, or replace the
    lane after its retry limit. Do not repeat an identical attempt. When the same error
    text returns, run the advisor `repeat` checkpoint before the next hypothesis.
12. Reconcile state before every resume or monitor pass. If state, branches, worktrees,
    PRs, comments, or live owners disagree, record each divergence before taking action.
13. Raise each finished slice as a draft PR immediately. Keep each PR to one concern and at
    most 500 changed lines excluding lockfiles and generated files. Dispatch QA to a background
    `qa-verifier` lane, then run the adversarial health check once it completes, before it goes
    ready for review.
14. Keep the finish predicate fixed. A plateau changes the approach, not the target. Stop only
    when the predicate is met or every slice is at an end (`skills/coordinate/SKILL.md`, Exit).
15. When the router's Final report rule applies, render the run report with
    `skills/html-report/SKILL.md` first so the checkpoint reviews it. Run the advisor `done`
    checkpoint on the PR set, evidence, and final predicate result before any PR goes ready for
    review (`skills/advisor/SKILL.md`). Resolve each gap it names or record why it does not
    apply.
16. Carry each PR through the gates in `skills/pr-to-merge/SKILL.md`, parent first, until it is
    at an end (`skills/coordinate/SKILL.md`, Exit), with each gate's head SHA in `review`.
17. While a PR waits on a person, report it, wait by that skill, and return to step 16 when
    they act. At an end, stop the monitor and record the terminal state, with the full dossier
    for a fence, or the PRs, evidence, discarded attempts, and final predicate result. Refresh
    the run report if one was rendered, and give its path or link.
18. Run the morning audit from the ledger, even while a PR waits: every row maps to a real
    action, every evidence pointer resolves, and every important pivot or abandoned approach is
    recorded.

## Finish condition

Every required slice is at an end (`skills/coordinate/SKILL.md`, Exit). This playbook performs
no PR merge, deployment, data deletion, secret change, or other irreversible action.
