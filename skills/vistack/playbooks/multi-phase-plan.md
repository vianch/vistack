# Playbook: multi-phase-plan

**Match when work is large, cross-cutting, or has no narrow route.** The deliverable is a
plan a fresh coordinator can execute. Do not implement while writing it.

## Steps

1. State the end-state predicate, affected repositories or services, rough unit count,
   expected effort, dependencies, and wall-clock budget. If one agent can finish it in the
   current session, use `overnight` instead.
2. Read the principles index. Use `foundational-thinking` to identify shared data and
   scaffolding, `subtract-before-you-add` to remove unnecessary units, and
   `never-block-on-the-human` for reversible planning choices.
3. Explore the affected area in disjoint read-only slices. Each finding cites files, lines,
   commands, or artifacts. Keep the main plan compact.
4. Settle empirical questions with `prototype` before asking the human. Ask only about a
   product decision or public contract that no experiment can settle. Record unresolved
   readings and their consequences as FENCE 2 dossiers.
5. Write one plan section per PR or independently verifiable unit. Every section names the
   files, owner, dependency, check, evidence, and rollback or stop condition. A unit whose
   shape is contested or expensive to reverse gets `architect` before its section is final.
6. Build the conflict matrix. Shared files serialize. Disjoint units may run in parallel in
   separate worktrees. Re-cut a plan whose matrix is dense.
7. Choose `autopilot-stack`, `autopilot-full`, or `overnight` as the execution playbook and
   name the person who merges. viStack stops each PR at ready to merge.
8. Run the advisor `plan` checkpoint, including its blind-spot pass, on the plan sections
   and conflict matrix (`skills/advisor/SKILL.md`). Revise the plan, or record the evidence
   that rebuts each point.
9. Validate the plan with the repository's structural checker when one exists. Otherwise
   run `scripts/check-playbooks.mjs` and inspect every referenced path.
10. Record the plan path and evidence in the ledger. Stop planning here. Execution begins
    only when the chosen execution playbook is entered. Render the plan as a page with
    `skills/html-report/SKILL.md` when a human will review it.
