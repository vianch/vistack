# Playbook: perf-issue

**Match when a measured performance problem needs one fix.** The measurement decides. A
sustained search against a target uses `overnight` or a separately scoped queue.

## Steps

1. State the slow behavior, the matching surface, the metric, the direction that is better,
   and the finish threshold.
2. Capture a baseline with the repository's performance or control procedure. Record the
   command, workload, commit, repetitions, and artifact path. When timing is noisy, prefer a
   deterministic proxy such as an instruction, operation, query, or allocation count. The
   tier owner checks the baseline in.
3. Run `how` or the repository's equivalent read-only architecture pass. Use the trace to
   form hypotheses. Do not claim a bottleneck from source inspection alone.
4. Choose one hypothesis and one variable to change. Prefer deletion before caching,
   batching, indirection, lazy work, or scheduling. Name the mechanism the trace supports.
5. If the fix crosses a function or service boundary, record the design decision and run the
   advisor `plan` checkpoint on it before implementation (`skills/advisor/SKILL.md`).
   Dispatch one owner at its tier (`skills/coordinate/SKILL.md`, Dispatch rules) in one
   worktree with a precise scope.
6. The owner captures the post-fix artifact with the same workload and measurement
   procedure and runs the regression checks.
7. Compare baseline and post-fix artifacts. An inconclusive or wrong-surface result is not a
   pass. Revert a change that does not beat noise or breaks the regression gate.
8. Record the baseline, post-fix value, delta, and artifact paths in the ledger and PR.
   The owner leaves a guardrail check that fails when the metric regresses past the new
   value (`skills/build-the-lever/SKILL.md`).
9. Open one scoped draft PR below 500 changed lines through the project PR skill. Dispatch a
   background `qa-verifier` lane on it (`skills/coordinate/SKILL.md`, QA lanes), then run
   `health-check`, briefed by `skills/coordinate/references/health-check.md`.
10. Run the advisor `done` checkpoint on the baseline, post-fix artifact, and delta before the
    PR goes ready for review (`skills/advisor/SKILL.md`). Resolve each gap it names or record
    why it does not apply.
11. Carry the PR through the gates in `skills/pr-to-merge/SKILL.md` until it is at an end
    (`skills/coordinate/SKILL.md`, Exit), with each gate's head SHA in `review`.
12. Report the metric, baseline, result, delta, artifact, and any remaining hypothesis.
