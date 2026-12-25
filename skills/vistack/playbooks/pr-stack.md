# Playbook: pr-stack

**Match when a finished branch or an open PR of the operator's needs to reach ready to merge,
as one PR or a parent-to-child chain.** After step 1, an open PR starts at the first step that
still applies to it; each earlier step stays in the list as `skip: PR already open`. A request
for one gate runs only the steps that gate needs (`skills/pr-to-merge/SKILL.md`, Grant); the
others stay as `skip: not asked for`. The human merges.

## Steps

1. For an open PR this run did not open, check whose it is (`skills/pr-to-merge/SKILL.md`,
   Grant). When it is not the operator's, change nothing and stop there.
2. Measure the diff against the base branch. Exclude lockfiles and generated files. Record
   the changed-line count.
3. Count concerns. One reason for the change is one PR.
4. If the diff is at most 500 lines and has one concern, keep one PR. Otherwise run
   `stack-split` and split by concern before size.
5. Order the chain so every link compiles, passes its checks, and is independently reviewable.
6. Pass every diff through comment cleanup (`skills/pruning-comments/SKILL.md`) before
   opening it.
7. Open each PR through the project PR skill as a draft, with the correct base and issue link,
   and with the concern, acceptance checks, evidence, and chain position in its body.
8. Run the project CI checks. Send a red result to `devops` for triage under
   `skills/prove-it-works/SKILL.md`; only a caused-by-diff failure returns to the owning slice.
9. Dispatch a background `qa-verifier` lane on each PR's own environment
   (`skills/coordinate/SKILL.md`, QA lanes), then run `health-check`, briefed by
   `skills/coordinate/references/health-check.md`. Route each defect to its owning slice.
10. When the router's Final report rule applies, render the run report with
    `skills/html-report/SKILL.md`. Then run the advisor `done` checkpoint on the PR set and its
    evidence (`skills/advisor/SKILL.md`). Resolve each gap it names or record why it does not
    apply.
11. Carry each PR through the gates in `skills/pr-to-merge/SKILL.md`, parent first, until it is
    at an end (`skills/coordinate/SKILL.md`, Exit), with each gate's head SHA in `review`.
12. Record each PR, head SHA, and phase in the state file, ledger, and session record. Report
    each PR as ready to merge, as waiting, on whom and for what, or as done with the one gate
    asked for, and then offer the rest. Never merge.
