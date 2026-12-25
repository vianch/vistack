# Health-check brief

Read this before running `health-check`, whatever the playbook. The agent has only what its
brief gives it.

Every brief names the PR and its head SHA, the acceptance criteria, the slice's file list, and
the QA results table with its screenshots and video manifests, or the recorded reason QA was
skipped. When a row's `head` is older than the PR head, the brief also names the push that left
it standing and why it did not affect that scenario (`skills/pr-to-merge/SKILL.md`, After a
late push).

A slice that fixes a defect also carries its proof, because the agent checks the fix itself
instead of trusting the owner's report. That holds for any fix, including a bug ticket built by
`autopilot-stack` or `autopilot-full`.

| The proof is | Give |
|---|---|
| a test | the captured output of that test failing before the fix, the test command, and the worktree that holds the PR head |
| a runtime artifact | the captured reproduction before the fix, and the QA lane's replay of the same scenario on the PR head |

The slice owner saves the failure before fixing (`agents/implementer.md`, step 1). When it was
never captured, return the slice to its owner to capture it on the base branch first; without
it the check cannot pass.
