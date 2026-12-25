# Playbook: autopilot-stack

**The default for a groomed ticket.** Build and verify a linear reviewed stack unattended. Each
PR ends ready to merge. The human merges.

## Steps

1. Confirm the groomed ticket, checkable finish predicate, verification target, and
   credential path. Missing inputs route to the matching fence.
2. Confirm the git realm and base branch. Do not add or fetch an unapproved remote.
3. Resolve host paths. Create state and ledger records before dispatch. Record the objective,
   permissions, escape hatch, and one monitor owner.
4. Run the readiness gate. Dispatch `groomer` for reversible omissions and re-gate. A product
   decision is FENCE 2.
5. Dispatch `analyst` for the cited impact map and coverage gaps.
6. Dispatch `planner` for slices at most 500 changed lines, independent checks, file
   ownership, dependencies, and the conflict matrix.
7. Run the advisor `plan` checkpoint on the impact map, slices, tiers, and conflict matrix
   before dispatch (`skills/advisor/SKILL.md`). Apply or rebut each point with evidence.
8. Establish exactly one monitor and verify it is live. Do not dispatch while this startup
   gate is unproven.
9. Create one worktree per eligible slice. Assert directory count equals in-flight slice
   count before each wave.
10. Dispatch parallel slices at their planned tier and serialize shared files. Each
    completion is drained as a queue event, verified, and followed by the next eligible
    dispatch. Start with one pilot when the pilot rule in `skills/coordinate/SKILL.md`
    applies.
11. Each slice runs its check, implementation, lint, tests in the run order of
    `skills/prove-it-works/SKILL.md`, and comment cleanup (`skills/pruning-comments/SKILL.md`).
    A stalled slice enters `blocker` without stopping independent slices.
12. Open each finished slice as a draft PR immediately. Use `stack-split` before opening when
    the diff is too large or carries multiple concerns.
13. Dispatch a background `qa-verifier` lane against each PR's own target
    (`skills/coordinate/SKILL.md`, QA lanes) to capture evidence at every assertion point.
14. Once the QA lane completes, run `health-check`, briefed by
    `skills/coordinate/references/health-check.md`, against acceptance criteria, diff hunks,
    QA scenarios, and screenshots. Route every defect to its owning slice.
15. Update state, ledger, and session record on every transition. Record skips explicitly.
16. At every monitor pass, reconcile state with branches, worktrees, PRs, and agent status.
    Count only side effects as progress. Replace a lane that exceeds its limit without a
    side effect.
17. When the router's Final report rule applies, render the run report with
    `skills/html-report/SKILL.md` first so the checkpoint reviews it. Run the advisor `done`
    checkpoint on the PR set, QA evidence, and health-check verdicts before any PR goes ready
    for review (`skills/advisor/SKILL.md`). Resolve each gap it names or record why it does not
    apply.
18. Carry each PR through the gates in `skills/pr-to-merge/SKILL.md`, parent first, until it is
    at an end (`skills/coordinate/SKILL.md`, Exit), with each gate's head SHA in `review`.
19. Stop the monitor when every slice is at an end (`skills/coordinate/SKILL.md`, Exit). Report
    PRs, evidence, ledger, open fences, and next action. Never merge. Refresh the run report if
    one was rendered, and give its path or link.
