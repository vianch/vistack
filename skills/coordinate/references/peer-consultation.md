# Consult the other coding agent

Use one consultation for a concrete question whose answer could change a decision. Examples
include choosing between two designs or checking a diagnosis before retrying. Use the normal
dispatch path for implementation, QA, and routine reviews.

1. Write a short brief with the question, the decision it informs, and the relevant excerpts
   or observations. Include the context needed to answer because the peer starts in an empty
   temporary directory. Send only task material authorized for the target provider. Keep
   credentials, unrelated transcripts, and customer data out of the brief. Put the brief file
   outside the consuming repository's tracked files (for example the run's state directory),
   or pipe it with a heredoc.
2. Run the command with the absolute path to the bundled
   `skills/coordinate/scripts/consult-peer.mjs`. `HELPER` below is that path. Pick `codex`
   from Claude Code or `claude` from Codex.

   ```sh
   node "$HELPER" codex < brief.txt
   node "$HELPER" claude < brief.txt
   ```

   The target needs a signed-in CLI on `PATH`. The helper starts a fresh, non-persistent turn
   using the target CLI's default provider and model. Claude starts with no built-in tools
   and strict MCP configuration. Codex disables shell, web search, apps, plugins, hooks,
   goals, and image tools; --ephemeral leaves it no thread store to spawn sub-agents from.
   From Codex, the helper needs network access: approve the escalated command, or run Codex
   with sandbox_workspace_write.network_access=true. A codex exec lane with approvals off and
   no network cannot consult, and the helper says so.
   Use the caller's background command support for longer turns. The default timeout is 120
   seconds. `--timeout SECONDS` accepts 1 to 300. The peer keeps no memory between calls.
   For a follow-up, send a new brief with the earlier question and reply.
3. Use stdout as the peer's answer only on exit 0. On failure the helper emits an error to
   stderr and leaves stdout empty. Preserve the failure as evidence and continue with the
   available evidence if the run can proceed. Errors carry the tail of the peer CLI's stderr;
   use it to diagnose login or network failures. A login failure usually shows as a timeout
   carrying the CLI's stderr. Check the target CLI and its login directly when it exits
   before replying.
4. Check the answer against the repo and the run's permissions. Apply or rebut the advice with
   evidence. If it changes the run's decision, record the decision and its evidence in the
   existing ledger. Save the reply as a run artifact when it is needed to explain the decision.

If the user explicitly asks to reach a particular running session, use its existing authorized
live transport and verify the recipient. This helper creates a new turn without attaching to
running threads. [Concord documents live prompts and replies](https://github.com/Get-Concord-AI/concord-mcp#the-tools).
