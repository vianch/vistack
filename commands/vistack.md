---
description: "Route a unit of engineering work — issue, task, bug, feature, refactor, design implementation — through viStack"
argument-hint: "<what you observed or want>. Done means <checkable condition>. Keep <behaviour that must not change>."
---

# /vistack:vistack

Invoke the `vistack` skill and follow it as executable instructions, starting at Step 0.

Contract paths such as `skills/...` resolve from `${CLAUDE_PLUGIN_ROOT}`. Put that root for a
literal `CLAUDE_PLUGIN_ROOT` in any file you read.

The request is `$ARGUMENTS`. If it is empty, ask for one sentence describing what was
observed or wanted, and a finish condition — then continue. Do not enumerate the skills
available; the router matches the playbook.

Once this command has run, the session is in viStack mode. Subsequent turns stay in the
mode without re-invoking the command. `new task` forces a fresh playbook match.

This is the canonical command. `/vistack:run`, `/vistack:orchestrator`, and
`/vistack:coordinator` are equivalent aliases.
