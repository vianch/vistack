---
name: session-ledger
description: "Keep one status comment on the parent issue with each slice's branch, PR, and phase, and keep session ids and resume information in the state file. Use after dispatch and every phase transition."
---

# session-ledger

One comment on the parent issue, or one host-local equivalent when the host has no issue
surface. It tells anyone reading the issue what is in flight. What it takes to resume the run
stays in the state file, because people outside the run read the issue.

**Upsert, never append.** A second comment splits the truth in two and the older one starts
lying immediately.

## When to write it

- **Immediately after each dispatch** — not at the end of the phase.
- On **every** transition: a PR opening, a QA result, a blocker, a pause, a slice reaching
  merge-ready.
- After `session-pickup` reconciles.

## The record

The title and the four columns are exact:

```markdown
## Engineering work — status

| slice | branch | PR | phase |
|---|---|---|---|
| primitive | `user/issue-progressbar-primitive` | [#21611](…) | qa |
| swap-account | `user/issue-progressbar-swap-account` | — | implementing |
```

## Contents rules

- One row per slice and nothing else. A run with no slices uses the PR number as the slice. A
  run with neither a slice nor a PR has no row, so it skips the comment. A finished slice keeps
  its row with its final phase.
- Leave out coordinator, QA, and monitor rows, roles, models, session ids, worktrees, the
  resume command, and the ledger, state, and report paths. The state file holds the run's
  detail, and the operator gets the paths in the thread.
- `phase` is the slice's `phase` in the state file, word for word. A branch or PR that does not
  exist yet is `—`. Never blank, never invented.
- No credentials, no screenshot contents, no file bodies.
- External posts use the project's ordinary human voice and contain no automation attribution
  or internal product, invocation, role, skill, model, or host name. This includes the issue
  title, PR title, description, comments, review feedback, and QA results. A slice name is
  public here, so it uses the project's words too.

## Upsert mechanics

`ISSUE` is the issue number. The lookup takes only the authenticated user's comments, because
anyone can post one with this title. It also matches the title older runs used, so an open
run's comment is rewritten in place. When the login cannot be read, stop: an empty lookup would
append a second comment.

```bash
# find it
ME=$(gh api user --jq .login) || exit 1
COMMENT_ID=$(gh api "repos/{owner}/{repo}/issues/$ISSUE/comments" --paginate \
  --jq '.[] | select(.user.login == "'"$ME"'") | select(.body | startswith("## Engineering work — status") or startswith("## Engineering work — agent sessions")) | .id' | tail -1)

# update in place, or create the first one
if [ -n "$COMMENT_ID" ]; then
  gh api --method PATCH "repos/{owner}/{repo}/issues/comments/$COMMENT_ID" -F body=@comment.md
else
  gh issue comment "$ISSUE" --body-file comment.md
fi
```

Match on the title line, not on position — other comments arrive between updates.

If the search returns more than one match, an append already happened: keep the newest, edit
the others down to a single line that points at it and drops the title, and append a ledger
row recording the duplicate. Do not delete a comment.

## Resuming

`coordinator_session_id` in the state file resumes the run; a slice's `session_id` resumes only
that slice. Copy session ids, never reconstruct them. The operator gets the resume command in
the thread, never on the issue. Attach to a live session with `claude attach <id>` on Claude
Code, or the host's own thread or session resume operation on Codex.
