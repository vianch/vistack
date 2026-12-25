# Playbook: session-pickup

**Match when a prior run must resume after its session is gone.** State records intent. The
ledger and the repository record reality.

## Steps

1. Resolve the host and slug. If no slug is supplied, list state files with modification
   times and ask which run to resume.
2. Read `<state-root>/<slug>.json`, preserving unknown fields; a state file without
   `glossary` runs the check in `skills/understanding-with-docs/references/glossary-check.md`
   and records it. Read the ledger from the end
   backward until every slice's phase and last decision are clear. A run report under
   `<state-root>/reports/` is a rendering; reconcile from the state file and ledger, never
   from the report.
3. Reconcile intent against `git worktree list`, branches, PR state, issue state, and live
   agent status. A persisted active monitor is not proof that it is running.
4. Record every divergence as `reconciled` before changing state. Do not silently infer that
   a merged PR, missing branch, or pruned worktree is still active.
5. Rebuild the sets of finished, in-flight, blocked, and never-started slices. Read the
   finish predicate. Missing criteria are FENCE 2 before unattended work resumes.
6. Re-create only needed worktrees. Keep one worktree per in-flight slice and serialize all
   shared-file work.
7. Reclaim exactly one monitor. Reset its last-pass time and record the new owner and wake
   mechanism. Skip this only when every slice is at an end.
8. Update state, ledger, and the session record in that order. In state, replace
   `coordinator_session_id` and each resumed slice's `session_id` with the new ids.
9. Resume at the earliest unfinished phase under the playbook named in state, within its
   recorded `permissions`; without any, PRs stay drafts
   (`skills/coordinate/references/state-file.md`). An open PR resumes at the gate its `review`
   field shows, after the late-push check, and a merged one after the merge
   (`skills/pr-to-merge/SKILL.md`). Redo a verified unit only when its evidence is now invalid.
