# Host adapters

Detect the host from the available plugin surface before running a playbook.

## Claude Code

Claude Code uses `commands/vistack.md`, Claude agents, `.claude/state/`, and
`.claude/worktrees/`. Use the wake rules in `skills/coordinate/SKILL.md` to schedule
the next monitor pass.

## Codex

Codex runs the shared playbook in the current thread and uses `.codex/vistack/state/` and
`.codex/vistack/worktrees/`. The thread may write only after explicitly adopting the owning
role's contract, such as `implementer`, `senior-implementer`, or `qa-verifier`, recorded as
a `dispatched` ledger row naming the role and tier; the coordinator role itself never
writes. If the host cannot keep a process alive after the thread ends, record that
limitation and leave a resumable state file. Never claim that an overnight monitor is active
without a live owner and wake mechanism.

For independent read-only or scratch-directory work, use a native agent when its tools and
write scope satisfy the brief. Otherwise use a separate `codex exec --ephemeral` process.
Use `--sandbox read-only` for a reader and `--sandbox workspace-write -C <scratch dir>` for
a scratch writer. Add `--skip-git-repo-check` only when the preselected scratch directory
is outside a Git checkout. Preserve the same permissions and evidence bounds either way.
Inherit the host's configured model unless the brief requires a supported override. When
independent execution is unavailable, record the reduced independence and follow the
role's fallback. Adopt worktree-writing roles sequentially in the thread.

On Codex a Claude-only step stays in the task list, skipped under Step 2 with the host as
the reason: do not run `/loop`, `claude attach`, Claude issue-comment upserts, or
Claude-only agent declarations. Continue the equivalent phase in the current thread unless a
real fence is reached.

## Paths on both hosts

The state root and worktree root are selected once per run. Never mix Claude and Codex roots.
A run resumes on the host that created it.

Contract and script paths resolve from the plugin root, on Codex the installed plugin path.
Claude Code fills in `${CLAUDE_PLUGIN_ROOT}` only in a loaded skill, command, or agent body. A
file opened with Read or `cat` keeps the literal text and Bash has no such variable, so put
the root in yourself. A dispatcher fills a brief's `{PLUGIN_ROOT}`. Keep the working directory
in the consuming repository, where switch files, decision history, and run state resolve.

