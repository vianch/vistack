---
description: "Review the PRs that ask for your review and answer the comments that tag you, every 30 minutes, until you switch it off"
argument-hint: "on [--realm host/owner] | off | status | pass [--realm host/owner]"
---

# /vistack:review-watch

Invoke the `review-watch` skill at `skills/review-watch/SKILL.md` and follow it as executable
instructions. The argument is `$ARGUMENTS`; an empty argument means `status`.

Contract paths such as `skills/...` resolve from `${CLAUDE_PLUGIN_ROOT}`. Put that root for a
literal `CLAUDE_PLUGIN_ROOT` in any file you read.
