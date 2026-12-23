# Deck: the Decisions tab

What the deck asks the fork layer and what the tab shows. The other tabs and the options are in
[`deck.md`](deck.md).

The deck asks the fork layer itself at three moments, for three decision types
(`DECISION_TYPES` in `laya/schema.py` lists them all):

- **Every prompt**, `tier-selection`: when a turn starts, the deck asks about the prompt.
- **The match path**, `playbook-selection` and `intake-analysis` as well: on the session's
  first prompt, or a prompt that begins with `new task`, the deck also asks which playbook
  fits the prompt as typed and what intake makes of it.
- **Every subagent spawn**, `tier-selection`: the deck asks about the spawn's description and
  prompt. In `apply` mode it decides before the spawn, because the answer sets the model.

Every other type comes from the coordinator's own calls at the boundaries in
`skills/laya-decision/SKILL.md`, which the deck reads from the decision history (below). The
deck does not ask them because each needs fields only the coordinator holds.
`dispatch-readiness` is the clearest case. The deck has no brief, acceptance criteria,
verification command, or writable files to send, so the policy would answer `hold` at .99 for
every request, a confident and misleading answer.

Three inputs are not asked, because the engine sees only the request text and would tier them
as slices: a subagent's hand-back (a prompt that opens with `<agent-message`), a background
task's end (`<task-notification`), and the spawn of a read-only role (advisor, analyst,
groomer, health-check, planner, researcher, reviewer, whatever prefix it carries).
Each leaves a row led by `not a slice`, with the reason on its final line. It counts as
`not asked` in this session's tally, never as a fork asked, and the Types block leaves it out.
A fork the engine itself marks `outputs.slice_like` false (`docs/guide/decision-engine.md`)
also leads with `not a slice`; that one was asked, so it counts.

Each question the deck asks is one call:

```
python3 <vistackRoot>/scripts/vistack-decision.py decision <type> --backend auto [--history <file> | --no-history] [--config <file>]
```

with `{"metadata": {"source": "main-turn" | "agent-spawn"}, "task": {"request": "<text, at most 2400 characters>"}}`
on stdin. Deterministic policy answers first. The tiers you turned on with
`/vistack:decisions-on` answer only the split forks, Jev first, then the Cloudflare and Ollama
tiers. A `mechanical` tier maps to the model in `agents/implementer.md`, and a `complex` tier
maps to the model in `agents/senior-implementer.md`. The suggestion and viStack's own dispatch
therefore agree on the default, which the coordinator's `model-selection` may move.

The decisions run on the session's timer, never inside a hook, so a slow tier does not hold
a prompt or a spawn. The exception is `apply`, which has to decide before the spawn. Forks have
their own queue, so buttons do not wait for them.

When the deck asks with history on, it reads the history file once after the last fork of a
prompt or spawn (a read already queued is not queued again). The Types block and the main
session's rows catch up without waiting for the next Bash call.

When the consuming repository has `.claude/vistack/`, the decision and its outcome are written
to `decision-history.jsonl` there, so the fork layer's review (`vistack-decision feedback`)
sees them. Elsewhere the deck runs the decision with `--no-history`.

## Forks from the main session

The deck reads the main session's CLI forks from the same file, with each status read. A Bash
call of `vistack-decision.py decision` queues one, and several calls can share it. It keeps the
last 200 `decision` rows of any
type, stamped at or after the second the session started, one per decision id, marked `$`.
Rows the deck wrote (`metadata.source` `main-turn` or `agent-spawn`) and lines that are not
JSON are skipped. A history over 4 MiB, the read limit, is not read: the Types block shows
`history too large:` with the file's size, and says the main session's forks are not shown.

## The Types block

The top of the tab lists every decision type in the engine's order, plus any other type the
history holds, so a type nobody asked is visible. The heading counts the types asked this
session. Each row has these columns:

| Column | Shows |
|---|---|
| `type` | The decision type |
| `now` | Forks asked this session. The deck's skipped inputs are not counted |
| `all` | Forks in the whole history file; `-` when the file could not be read and the status gave no count |
| `margin` | Mean confidence over the history, read as a margin (see the legend below) |
| `fall` | Share of those forks the deterministic fallback answered, meaning no tier settled them |
| `by` | Who asks the type: `deck` for the three above, `coord` for the rest |
| `last` | The last action, or `never asked` when the session and the history hold no fork of that type. A `tier-selection` the engine marked not a slice reads `not a slice` |

A row with no forks is dim, and the row for the active filter is in the accent color. A pane
too narrow for `last` cuts each row at its width. A legend line under the block explains the
columns. Filtering to a type with no fork this session says who asks it and when
(`the coordinator asks it before each dispatched ledger row`), so an empty filter reads as a
call not yet made, not as a bug. The coordinator's side is in `skills/laya-decision/SKILL.md`,
Boundaries: a boundary call it skipped shows here as `never asked`.

## The fork layer block

Below the Types block, the block shows the fork layer as the deck last read it:

- **Mode**, from the `jevMode` option, in the `Fork layer` heading as `jevMode <mode>`, with
  the number of forks in the engine's history (`· N in history`).
- **Ladder**, the tiers in the order they are tried, each with its readiness: policy; Jev with
  its key present or missing, or a recent refusal; Cloudflare with the Neurons used out of the
  daily cap, or a missing token or account; Ollama reachable, down, or its model not pulled.
  Jev and Cloudflare show as off until you opt in. When the models are off, the block says
  the policy answers alone and names `/vistack:decisions-on`.
- **Asked on**: each prompt and each subagent spawn with `tier-selection`, and in `apply` mode
  before a built-in spawn. **And on** the first prompt or `new task`: `playbook-selection` and
  `intake-analysis`. **Not asked, no slice** names the three skipped inputs. **Other types**
  names the coordinator's CLI calls, read from the decision history, and shows even when the
  status failed.
- **How**: the command, the stdin shape, and the history file in use.
- **History by type**: forks per type across the whole history, with the mean confidence,
  from `decisions status`'s `forks.by_type`.
- **This session**: forks asked, how many were sharp and how many split, a count per answering
  tier, the count of failed and still-asking forks, and `not asked` for the skipped inputs.
  The per-type count is the Types block's `now` column.
- **A legend line**, `confidence = the margin between a model's top two odds`. Jev's
  confidence is that margin (a .73 and .27 split reads .46), not a chance of being right, so a
  rejection note reads `margin 0.300 is below 0.650`, where the engine's text says
  `confidence`.

The deck reads this with `vistack-decision.py decisions status`, which sends
nothing off the machine and never probes a backend. It runs at session start, on the deck's
Refresh, on the tab's own Refresh button, after `/vistack:decisions-on` or
`/vistack:decisions-off` runs, whether as a command or as a `vistack-decision.py decisions
on|off` call in Bash, and after a Bash call of `vistack-decision.py decision`. A status that fails shows `decisions status failed:` with the reason.

Nothing fails silently. When `jevMode` is `off` the tab says "model suggestions are off
(jevMode)" and asks nothing. When the script cannot be found it says "vistack-decision.py not
found: set the vistackRoot option", and a fork the deck tries anyway turns into a failed row
reading `script not found`.

## A fork row

A row appears when the fork is asked and changes in place as the process returns. It takes two
lines. The first holds the time, a mark for the trigger, the decision type unless it is
`tier-selection`, and the subject: the prompt, the request, or for a subagent the nickname and
its description. The second leads with what was chosen, then the confidence, the tier that
answered, whether the fork was sharp or split, how long the call took, and `applied` when the
deck set that model:

```
10:04 ⌨ fix the failing upload test
   complex ▸ Opus 5.5 · .94 · jev · sharp · 0.5s
10:04 ⌨ playbook-selection fix the failing upload test
   playbook ▸ bug-fix · .92 · policy · sharp · 0.4s
10:12 $ model-selection implement slice A
   model ▸ step-up ▸ Opus 5.5 · .88 · policy · sharp
10:13 $ dispatch-readiness implement slice A
   dispatch ▸ hold · .99 · policy · sharp
```

Other types lead with a short label and the action (`intake`, `grooming`, `slices`,
`dispatch`, `progress`, `verify`, `seat`), the chosen option (`tool`, `file`), or the action alone
(`skill-improvement`). A pick saved by an earlier deck, with no action, reads as a tier row.
`t`, or the `type:` button, cycles the filter: all, then each decision type in the
engine's order, whether or not this session holds one, then any other type seen. The deck
keeps the choice in its store.

- `asking the fork layer…` means the process has not returned yet.
- `failed: …` means there is no answer: the exit code and the first line of its error, `parse
  failed` when the output was not a decision, or `script not found`. The row stays, in red.

## The expanded detail

Pressing a row shows the whole chain:

- **asked**: the time, the trigger, the decision type, and how long the call took.
- **sent**: the metadata source and the size of the request, then the command and the history
  file.
- **policy**: whether the deterministic policy answered sharp or split, and its rationale.
- **ladder**: one mark per rung, then a line for each rung that was rejected or unavailable,
  with the reason, or that answered, with its tier and confidence. A rung that answered under
  its floor ends its line with `agrees: <action>` or `dissents: <action>`, against the
  policy's action.
- **votes**, when the engine reported any: `corroborated by` the tiers that agreed under their
  floors, `dissent` from the tiers that did not, `margins` per tier, and `model`, the model
  that served the answer (`jev-latest` is unpinned, so this is the record). These keys are
  left out of the `out` lines.
- **P** and **signals**: the probability for each tier, the contract-change score, the signals
  that pointed to complex or mechanical, the flags, and whether a pattern or a tier mismatch
  was found.
- **type** and **out**, for any type but `tier-selection`: the type and action, then one line
  per output key with its value, eight at most, each cut to the line.
- **final**: tier, then role, then model, then the apply reason (below). For a request that is
  not a slice, `not a slice` and either the skip reason or `no model to suggest`. For any
  other type, what was chosen, marked advisory.
- **ran**: the model that actually ran and whether it matched, how the unit ended, its cost,
  and, once the outcome reached `decision-history.jsonl`, `outcome recorded` with the
  decision id. Any other type shows its decision **id** instead.
- **else**, **needs**, **changes if**, and **risks**: the alternatives the engine weighed, the
  evidence it wants before the choice holds, what would change it, and its risks.

## The apply reason

The last part of the final row says why the suggested model was or was not set. The deck
checks in this order, and the first match is the reason:

| Case | Reason shown |
|---|---|
| a skipped input | `<reason>: the deck asked nothing` |
| the deck set the model | `applied` |
| the fork came from a prompt | `advisory: a prompt has no model to set` |
| the main session asked it by CLI | `advisory: the main session asked it and decides` |
| a pick saved by an earlier deck, with no subagent type | `suggested; an earlier deck kept no reason` |
| the caller named a model | `kept the caller's model` |
| a viStack role (`vistack:` prefix) | `the coordinator picks this role's model (model-selection)` |
| a subagent type outside `general-purpose`, `Explore`, `Plan` | `the deck sets only general-purpose, Explore, Plan` |
| `jevMode` is not `apply` | `suggest mode; jevMode=apply would set it` |
| the fork is split | `not applied: the fork is split; the main session decides` |
| none of the above | `not applied: the answer named no model` |

## How the ladder line is derived

The deck builds the ladder from the answer, not from the configuration alone. Policy comes
first. The tier named in the answer's `backend` is the one that answered, and a tier whose
rationale ends "<tier> agreed at N." is marked as having agreed, at N. Each tier the
engine reported in `fallback_reason` (`docs/guide/decision-schema.md`) shows with that reason, cut
to 60 characters. It counts as answered when the tier left the decision to the main session, as
rejected when its answer was below its limit, set aside, or malformed, and as unavailable
otherwise. Rows recorded before 0.41.0 use one older wording and read the same way. A tier paused after repeated failures reads `skipped for Ns after
repeated failures`. Tiers after the answering one were skipped. A `deterministic`
answer was sharp and stopped at policy; a `deterministic-fallback` answer was split with no
tier to settle it, so it goes to the main session.
