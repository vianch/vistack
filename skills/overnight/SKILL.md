---
name: overnight
description: "Run a bounded engineering task while the user is away. Use when the user says going to bed, stepping away, run until done, or asks for unattended work with a checkable finish condition."
---

# overnight

Use `skills/vistack/playbooks/overnight.md` as the executable contract. This skill is a
direct entry point for the same mode.

Before starting, record the objective, the exact finish predicate, unchanged behavior,
granted permissions, withheld permissions, escape hatch, state root, worktree root, and
wake mechanism. Missing finish criteria are FENCE 2.

Run one task or a clearly bounded queue in isolated worktrees. Make one evidence-backed
change, verify it against the real artifact, commit only when the predicate moves, and
append the decision to the run ledger. Discard changes that did not help.

Keep one monitor, woken as the Monitor section of `skills/coordinate/SKILL.md` describes.
Reconcile its owner and the run state after restarts. A stale active flag does not keep work
alive. Stop on the predicate, a real fence, or the explicit user stop. A PR waiting on a person
does not stop a run its host can wake (`skills/pr-to-merge/SKILL.md`).

The morning report is the run report at `<state-root>/reports/<slug>.html`, rendered
through `skills/html-report/SKILL.md`.

viStack carries PRs to ready to merge and never merges them. Merging a PR, production
deployment or writes, data deletion, secret changes, and other irreversible actions remain
human-owned fences.
