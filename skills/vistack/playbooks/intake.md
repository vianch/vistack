# Playbook: intake

**Match when the request is raw or its ticket is not ready.** Intake writes no product code.
It ends by handing a specified unit to the matching execution playbook. The `intake-analysis`
and `grooming` fork calls are in the Boundaries table in `skills/laya-decision/SKILL.md`.

## Steps

1. Restate the observed behavior or requested change in one sentence. Preserve the user's
   scope and finish language.
2. Classify it as bug, feature, refactor, design implementation, performance, investigation,
   or unclear. A clear request goes straight to step 3. If it is unclear, name the two
   readings and, when a person can answer, ask one round about the problem in the format of
   `skills/understanding/references/grill.md`: which reading, who has it, what done looks
   like, and what must not change. Leave out what the request or the repository already
   answers. The round closes with those answers, with no second round or separate
   confirmation, and they feed step 3. With nobody to answer
   (`skills/never-block-on-the-human/SKILL.md`), keep both readings and continue.
3. State the finish predicate and unchanged behavior. If neither can be derived, stop at
   FENCE 2.
4. Dispatch `groomer` to verify claims against the repository, derive acceptance criteria,
   and create or update the ticket through the project's ticket skill.
5. Run the readiness gate. If it fails for a reversible omission, return to step 4 with the
   gate findings. If it needs a product decision, return FENCE 2 with both readings.
6. Dispatch `analyst` for an evidence-backed impact map. Every entry cites `file:line`, a
   command, or an artifact.
7. Resolve the host paths. Write `<state-root>/<slug>.json` with the ticket, predicate,
   unchanged behavior, impact-map path, and next playbook. Open `<state-root>/<slug>.tsv`.
8. Skip the session comment: an intake run has neither a slice nor a PR
   (`skills/session-ledger/SKILL.md`). The state file is the run's record; do not create a
   second one.
9. Hand off to the matching playbook, or `autopilot-stack` when the ticket is groomed and
   the user requested unattended execution. Record the handoff in the ledger.
