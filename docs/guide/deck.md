# viStack deck

The deck is a Claude Code mod that ships inside viStack: a docked pane with nine tabs that
shows what a session is doing, what it costs, and what waits on you. It is a hooks module
(`hooks/hooks.json` names `hooks/register.tsx`), so it loads with the plugin. Installing or
updating viStack and running `/reload-plugins` is all it takes. It runs in the Claude Code
terminal and the desktop app's Code tab. Codex, Grok Build, and OpenCode do not load it.

## Open it

- `/deck` opens the pane, or closes it when it is open.
- `/deck cost`, `/deck 3`, or any other tab name or number opens the pane on that tab.
- In the pane, keys `1` to `9` switch tabs, `g` opens or closes lazygit, and `t` cycles the
  Decisions tab's type filter through every decision type.

When a session starts, the deck opens on its own if the terminal is at least 144 columns
wide. Below that width it waits until you run `/deck` or widen the terminal. Turn this off
with the `autoOpen` option.

A pane docks beside the transcript, on the right, in the fullscreen layout. Outside the
fullscreen layout it opens inline above the prompt. A mod cannot place a pane on the left.

## Tabs

| Key | Tab | Shows |
|---|---|---|
| 1 | Board | What needs you, first, then what is running. Top to bottom: a status line (what the coordinator is doing and for how long, team size, advisor consults, cost, context fill); a delegates line that reads "coordinator delegates only" or counts the code edits the coordinator made itself; **Needs reply** (an open `AskUserQuestion`, a plan waiting for approval, a question that ends the last answer, or a waiting agent, each with a context view of what you asked, the tail of the answer, the files touched, and the cost); **Now** (running agents with face, nickname, what each is doing, and elapsed time, up to 5, then the coordinator's own running tool); **Last fork** (the newest fork on two lines, with a pointer to Decisions); **Monitors**, **Open PRs** (with CI and review state), and **Review watch**, each a fold; **Recent asks** (the last 3); and **Pending** (open tools, tasks, slices, and PRs, shown only when there are some). See below for Monitors |
| 2 | Agents | Each subagent with a nickname (drawn from a pool of more than 50 per role) and an animated ASCII face picked by role, its model, tokens, cost, and time, and what the fork layer suggested for it. The advisor seat counts its consults and shows the last one: model, tokens in and out, cost, and how long it took, then the first line of its advice, "advice redacted", or the error. A server-side advisor consult appears when the model request that made it ends, because the engine gives a mod no signal while it runs. A fallback advisor subagent shows "advising" until it answers. Comms, the messages between you, the coordinator, and the agents, are listed here and nowhere else. Also lists the skills the Skill tool ran, one row per finished call |
| 3 | Cost | The engine's session total next to the deck's estimate, a per-model table (requests, input, output, cache share, cost) that counts the advisor's consults under the advisor's model, cost by member as bars, a per-execution list (each main turn and each subagent, the newest 8), and Fork picks: the newest three forks on two lines each, with a pointer to Decisions for the full chain |
| 4 | Session | Context fill, the 5-hour and 7-day limits with reset times, recent tool calls with their durations and a tool histogram, Activity (tool calls per minute as a sparkline), and model requests (input, output, cache share, time) |
| 5 | Changes | The working tree, laid out like lazygit's Files panel and read-only. A header gives the branch with ahead and behind counts, then the last commit's short hash, subject, and age. Below it come the groups Staged, Unstaged, Untracked, and Conflicts, each with its file count and one row per file: a status letter, the path, and lines added and removed. A file with both staged and unstaged changes appears in both groups. A `·` marks a file the session edited. Pressing a row opens a diff preview of up to 24 lines under it, and pressing it again closes it. A Refresh button and the lazygit button sit above. A **This session** list follows: files edited, read from the Edit, MultiEdit, Write, and NotebookEdit calls, with lines added and removed, edit count, and how long ago. Outside the realm the working tree says why it is off, and the session list still shows |
| 6 | Timeline | Where the latest turn's time went: a strip of model, tool, and failed spans, totals for model, each tool, and idle, and the slowest steps. An advisor consult adds no span: its time is inside the request that made it |
| 7 | Flow | The workspace (directory, repository root, branch, remote, realm), viStack runs from `.claude/state/` and `.codex/vistack/state/` with each slice's phase, agent, model, PR, and blockers plus the last ledger row, and the slice worktrees |
| 8 | Decisions | A Types block with one row per decision type, then the fork layer: its mode, its ladder with each tier's readiness, how and when forks are asked, and this session's tally by backend and by type, then every fork of every decision type this session, the deck's and the main session's, newest first, filtered by type with `t`. Pressing a row shows the whole chain. See [deck decisions](deck-decisions.md) |
| 9 | Settings | Where the pane docks, theme, icon set, animations, the git realm, and a reset to defaults |

## Monitors and loops

The Board has a Monitors fold for background shells, `Monitor` watches, agents, workflows,
`/loop` wakeups, and scheduled crons. The fold's heading counts running and active rows, and
pressing it opens or closes the block. Inside, rows are listed in three groups, Running,
Active, and Ended (the last 10). Ended is folded behind `show ended (n)`. The Open PRs and
Review watch blocks fold the same way. Which folds are open is kept in the deck's store
(`deckFolds`), so it persists across sessions.

Each row is in one of seven states:

| State | Meaning |
|---|---|
| running | Executing now: a shell, a watch, an agent, or a workflow |
| active | Armed and waiting for its next fire: a cron or a `/loop` wakeup |
| done | Finished on its own |
| stopped | Ended by `TaskStop`, from the deck or the session |
| canceled | A cron deleted with `CronDelete`, or a `/loop` wakeup stopped |
| killed | The engine reported the task as killed. The row shows the engine's word |
| dead | The task failed or errored, or it left the engine's list with no end report |

The deck learns that background work ended from the session's task notifications, so a task
whose notification never arrives stays running until you press Stop. A watch past its
deadline with no report ends `dead` after a two-minute grace. When the deck has seen no end
report this session, it ends the watch as `done` and adds "no end report seen" to the row.
A report that arrives later replaces the guess. Starts come from the session's tool calls,
crons are read every 20 seconds while the Board is visible and when you press Refresh, and
the deck rescans for finished work when a main-session turn completes.

The deck reads only events that run for a user-tier plugin. An account's built-in
`cc-plugin-sec-default` routes `classic.*` (such as Stop and TaskCreated), `skill.prompt`,
`prompt.section`, `prompt.context`, `prompt.compose`, `attribution.text`, and `settings.read`
past such a plugin, so a hook on one never runs. The skills list and the Tasks open block
come from `tool.call` (`Skill`, `TaskCreate`, `TaskUpdate`, `TodoWrite`), and
`scripts/check-playbooks.mjs` fails a hook on a bypassed event.

### Review watch block

When `state.json` exists, the Board also draws a Review watch fold after Open PRs. The header
reads `on · <realm>` or `off`. The loop line reads "armed · rotates in …", "arming…",
"turning off…", or "not armed in this session", followed by "· last pass <ago>"; an error line, such as
"command not loaded" or "names no valid realm", sits under it. Below come the needs-you items,
in a warning color; the clean reviews, titled "reviewed, nothing to flag, awaiting your approval
(n)"; and the last 5 posts. Pressing a row shows its URL. A two-press Turn off button (no
hotkey) shows while the watch is on and no off is pending. Cancel on the watch's row, and Stop
all while a watch row is open, also switch the watch off. The deck arms the loop at session
start in an interactive session inside the realm, unless a pass ran within 40 minutes, and
starts a fresh one before the 7-day expiry. See [`review-watch.md`](review-watch.md).

### Buttons

- A running row has Stop. An active row has Cancel. Each needs a second press to confirm.
- "Stop all" stops every running row, with the same second press.
- An ended row has Relaunch, or the reason it cannot be relaunched.

Stop on one monitor row, Cancel on a cron, and the Agents tab's Stop turn and Kill run on their
own queue, so they do not wait on a poll. Stop all and Cancel on a `/loop` wakeup wait for the main queue, so that a
start still queued there applies first.

Relaunch re-runs the row from what the deck recorded when it started:

| Kind | Relaunch does |
|---|---|
| Shell | Runs the recorded command again in the background, when the command was recorded in full |
| Watch | Starts the same `Monitor` again |
| Agent | Hires a background agent again from its recorded prompt |
| Cron | Creates the same cron again. A cron that a `/loop` made runs that `/loop` again |
| `/loop` wakeup | Runs `/loop` again with the recorded arguments |

These cannot be relaunched, and the row says why: a row that is still running or active; a
workflow; a remote agent; a run monitor, which is a claim read from a state file; the cron
of an autonomous loop, which belongs to the session that started it; a `/loop` wakeup that
runs without a recorded prompt; and a shell whose command was cut short or never recorded.

Relaunch and New loop go through the session's permission check, the same as a tool call
the model makes, so a dialog can appear.

### New loop

The form sits behind a `New loop` fold, closed by default. It takes an interval (self-paced, `5m`, `10m`, `30m`, or `1h`) and a
prompt. Run, or Enter in the prompt, sends `/loop <interval> <prompt>` as if you had typed it,
and it waits until the session is idle. An empty prompt does nothing. A loop started this way,
or typed as `/loop ...`, can be relaunched later. The form is not drawn on surfaces without
text inputs or selectors.

### Keep awake

A chip and a selector set whether the machine may sleep: Off, While working (the default), or Always.
While working holds the lock while agents, turns, or monitors are in flight, and for two
minutes after. It counts work scheduled within 30 minutes, so a 30-minute `/loop` keeps the
machine awake for as long as the loop lives. Choose Off to let it sleep. Always holds the
lock all session. The setting is kept apart from the look settings, so Reset leaves it alone.

A lock prevents idle sleep and display sleep. It cannot stop a shutdown or a restart, and on
macOS closing the lid on battery still sleeps.

## Options

Set options in `~/.claude/settings.json` under `pluginConfigs`, keyed by the plugin name. They
also appear as rows in the `/config` menu.

```json
{
  "pluginConfigs": {
    "vistack": {
      "options": { "realm": "github.com/your-org", "jevMode": "suggest" }
    }
  }
}
```

| Option | Default | Meaning |
|---|---|---|
| `realm` | empty | The host and owner whose repositories the deck may run `gh` and lazygit against, for example `github.com/your-org`. Empty means neither runs. A repository whose `origin` is outside the realm shows why it was skipped |
| `jevMode` | `suggest` | `off`: no suggestion. `suggest`: show and record the fork layer's model pick. `apply`: also set that model on built-in subagent types (`general-purpose`, `Explore`, `Plan`) that named no model, only when the fork is sharp; a split fork is shown but never applied. The deck never changes viStack's own agents; the coordinator picks their model with `model-selection` |
| `autoOpen` | `true` | Dock the deck when a session starts and the terminal is wide enough |
| `lazygitLauncher` | `auto` | Where lazygit opens: `tmux` (a split), `ghostty`, `iterm`, or `terminal` (a new window). `auto` picks tmux when inside tmux, otherwise the terminal app you run |
| `vistackRoot` | empty | The folder that holds `scripts/vistack-decision.py`. Empty looks beside the deck and then in the installed marketplace copy |

## Decisions

When the deck asks the fork layer, the Types block, the fork rows, and the apply reason are in
[`deck-decisions.md`](deck-decisions.md).

## Cost

Each model request is recorded once, keyed by its loop, turn, and position, so a subagent's
request is never counted again in the main turn. The estimate prices input, output, cache
reads, and five-minute cache writes from the table in `hooks/lib/pricing.ts` (first-party
list prices). The engine's total, `$.session.usage().cost`, is the authority. A wide gap
between the two means a price row is out of date. A model with no row shows `≈?` and marks
the estimate as partial.

A request's usage leaves out the advisor's tokens. The deck reads each server-side consult's
model and tokens from the session transcript and prices them as a request of their own,
under the turn that made it when the deck saw that turn. A consult whose transcript rows
cannot be read shows its time and result with no price. A fallback advisor subagent is
priced from its own requests, once.

API retries are not visible to a mod. The Cost tab counts failed requests (no response
arrived) and tool calls that errored.

## lazygit

A mod cannot hand the session's terminal to another program, so lazygit opens beside the
session: as a tmux split inside tmux, or otherwise as a new terminal window. It runs as
`lazygit -p <directory>`. The close button and the liveness check match that exact
command, so another lazygit you opened elsewhere is left alone.

## What the deck reads and runs

`claude plugin validate .` lists every event the module hooks and every call it makes. The
deck:

- reads files under the session's directory (`.claude/state/`, `.claude/worktrees/`,
  `.codex/vistack/`) and a checkout's `.git/HEAD` to show its branch;
- runs `gh pr list` and lazygit only inside the realm. Inside the realm it also runs read-only
  git for the Changes tab, all as `git -C <root>`: `status --porcelain=v2 --branch`,
  `diff --numstat` and `diff --numstat --cached`, `log -1`, and, when you press a row,
  `diff` for that one file (`diff --no-index` against `/dev/null` for an untracked file).
  It reads the tree when the tab opens, every 10 seconds while the tab is showing, after a
  file edit, after a Bash `git` command that changes the tree, and on Refresh. It never
  stages, commits, stashes, or checks out. Outside the realm it reads only `.git/HEAD`;
- runs `vistack-decision.py decision tier-selection` for each fork,
  `decision playbook-selection` and `decision intake-analysis` on the match path, and
  `vistack-decision.py decisions status` for the fork layer block, and reads
  `.claude/vistack/decision-history.jsonl` with it. The status call sends nothing and never
  probes a backend. It also runs `pgrep` or `pkill` for lazygit;
- runs `sh -c 'grep …'` for the advisor's rows in this session's transcript,
  `${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects/*/<session id>.jsonl`;
- reads the review watch's `state.json` (under `VISTACK_REVIEW_WATCH_DIR`, else
  `~/.vistack/review-watch/`) every 5 minutes and on Refresh, and sends
  `/loop 30m /vistack:review-watch pass --realm <realm>` to arm the watch once the session is
  idle. To turn it off, it runs `node <plugin root>/skills/review-watch/scripts/watch-state.mjs
  off` with `VISTACK_REVIEW_WATCH_DIR` set to the directory it read, retries exit 1 (write lock
  held) up to 3 attempts 2 s apart, and falls back to sending `/vistack:review-watch off`;
- keeps the shown or hidden state of each fold in the plugin's store under `deckFolds`;
- reads the environment variables `HOME`, `TERM_PROGRAM`, and `TMUX`.

## Develop it

The module is TypeScript compiled by the engine:

- `hooks/register.tsx` registers the hooks.
- `hooks/engine/` does the work: event handlers, job queues, and reads and writes.
- `hooks/lib/` holds pure logic, which the tests cover.
- `hooks/tabs/` holds one view per tab.
- `types/index.d.ts` declares the session state contract.

These rules from `claude plugin validate` shape the code:

- `$` may be passed to a function declared at the top level of `register.tsx` or to an imported
  function declaration, never to an imported arrow function.
- Atoms are declared in each file that reads or writes them. An atom's default comes from
  `DEFAULTS` in `hooks/engine/defaults.ts`.

A matcher's value, such as the pane id, is also written in `register.tsx`, because
`claude plugin validate` reads it only there.

Check a change with:

```bash
claude plugin validate .
claude plugin test .
```

`scripts/verify.sh` runs both when the `claude` CLI is installed.
