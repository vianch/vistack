# Local decision engine

The local decision engine is an advisory subsystem for viStack. It returns typed
recommendations for orchestration decisions. It does not dispatch agents, create worktrees,
change state, merge pull requests, or replace the deterministic rules in the playbooks.

- [Model tiers](decision-tiers.md): Jev, Cloudflare, Ollama, thresholds, measurements, limits.
- [Schema and decision types](decision-schema.md): context, outputs, policy inputs, seats,
  model selection, integration points, adding a type.

## Architecture

```text
viStack context
    |
    v
DecisionContext -> deterministic policy --sharp--> typed Decision (fork: sharp) -> runs in code
                         |
                       split
                         v
                  refinement ladder: Jev (opt-in) -> Cloudflare clef-flash (opt-in) -> Ollama clef-flash (local, opt-in)
                         |
                  safety gates --pass--> typed Decision (fork: sharp) -> runs in code
                         |
                       fail -> deterministic fallback (fork: split) -> main session decides
```

The implementation lives in `laya/`. The command-line adapter is
`scripts/vistack-decision.py`. A caller may use the library directly or keep one process
alive with the JSONL server.

The deterministic policy is always evaluated first. When its confidence meets the threshold
(`--min-confidence`, default 0.65) the fork is **sharp**: it runs in code and no model is
asked. Only a **split** fork climbs the refinement ladder, and a tier's answer settles it
only when all of these checks pass:

1. The answer is a valid typed answer for the decision type.
2. The action is in the caller's available action set.
3. Confidence meets the configured threshold.
4. The result does not violate deterministic readiness, dependency, evidence, size,
   irreversibility, or shared-file gates.

Otherwise the next tier is asked, so each tier answers only the forks the tiers before it
left unsettled, whether those were unavailable, unsure, or rejected by a gate. A tier may
carry its own higher threshold; the Ollama model's is 0.85. After the last one the deterministic result is
returned with `fallback_used: true`, a reason, and `fork: split`. When a tier agrees with the
policy's own lean, the decision keeps the policy's rationale and the higher confidence.

Models do not re-read sharp forks because, on the labelled scenarios, every time hosted Jev
overrode a confident deterministic answer the override was wrong (6 of 6), and deterministic
accuracy fell from 100% to 91%. `--consult always` still asks the ladder on sharp forks and
records its answer in `outputs.model_opinion` for evaluation, without applying it.

A `tier-selection` request that is a hand-back (`<agent-message` or `<task-notification` at its
start) or a brief that declares a read-only role (`hooks/lib/non-slice.ts` lists the roles)
never reaches the ladder, not even under `--consult always`: no model can say which
implementer owns work that is not there. The policy sets `outputs.slice_like` false and answers
`complex` at 0.60 as a split fork. Every other request reaches the ladder, where the tier
question offers `not-a-slice`; a tier that answers it at or above its floor sets
`outputs.slice_like` false, keeps the fork split, and ends the climb. The deck leads those
rows with `not a slice`.

## Requirements and installation

The deterministic engine needs only Python 3.11 or newer and the standard library. It runs
on the same machines that run the plugin and is the default when no model is configured.

The local tier needs [Ollama](https://ollama.com) 0.35.1 or newer with the `clef-flash`
model, and each hosted tier needs its own credentials. The plugin installs none of them, and
`--backend auto` stays deterministic until Jev, Cloudflare, or an Ollama model is configured:

```bash
ollama pull clef-flash                                              # about 11 GB, once
python3 /path/to/vistack/scripts/vistack-decision.py decisions on --ollama-model clef-flash
```

## Running the commands

Every command reads and writes files under the current directory, so run it from the consuming
project. The script lives in viStack, not in that project.

| Host | Switch the models | Every other command |
|---|---|---|
| Claude Code | `/vistack:decisions-off`, `/vistack:decisions-on`, `/vistack:decisions-status` | `python3 /path/to/vistack/scripts/vistack-decision.py ...` |
| Grok Build | the `decisions-on`, `decisions-off`, and `decisions-status` commands it loads from viStack | the same script |
| OpenCode | the `vistack_decisions_toggle` tool | the `vistack_decision` tool, or the same script |
| Codex, a plain shell | `python3 /path/to/vistack/scripts/vistack-decision.py decisions on`, `off`, or `status` | the same script |

`/path/to/vistack` is the viStack checkout or the installed plugin folder. Codex has no
`decisions-*` commands. The Claude Code commands run the plugin's script through
`${CLAUDE_PLUGIN_ROOT}`, so they work from any consuming project.

## Default-on switch

The integration is enabled by default. That means viStack will ask the decision engine at
the documented decision boundaries when the host contract calls the hook. On a machine
with no configured model, `auto` still returns the deterministic viStack policy, so enabling
the integration does not add a cloud dependency or block a run.

Turn refinement off for the consuming project with `decisions off`, turn it back on with
`decisions on`, and inspect the effective setting with `decisions status` (Running the
commands, above).

The older `laya on|off|status` spelling still works as an alias.

The switch lives in the host's state root: `.claude/vistack/decisions.json` under Claude Code
and `.codex/vistack/decisions.json` on Codex and by default. `VISTACK_HOST=claude` or
`VISTACK_HOST=codex` takes precedence in a launcher. Otherwise a populated
`CODEX_THREAD_ID` wins over an inherited `CLAUDECODE=1`. A plain shell with none of the three
set writes the Codex root, which Claude Code stops reading once its own file exists, so set
`VISTACK_HOST=claude` to change the Claude Code switch from there. Under Claude Code a
switch written earlier to the Codex root is still read until `decisions on` or `decisions off` writes
the Claude one. An older switch file named `laya.json` is still read while no
`decisions.json` sits beside it, and the next `decisions on` or `decisions off` writes
`decisions.json` and removes it. `decision`, `serve`, and the history commands use the same root, so a toggle
and the decisions it governs never disagree. A one-request emergency
override is `--disable-laya`. The environment variable `VISTACK_LAYA_ENABLED=0` disables
refinement for every invocation in that environment and takes precedence over the file.
These switches select deterministic policy; they do not disable viStack routing, state,
evidence, or safety rules.

The same choices live in the switch file, which `decisions on` and `decisions off` create. A
repository can commit that file, so on its own it may only turn tiers off. `jev`, `cloudflare`,
a hosted `fallback`, or an `ollama_url` off this machine counts only after you name it, with
`decisions on --jev`, `--cloudflare`, or `--ollama-url <url>`. The same holds for an
`ollama_model` when `VISTACK_LAYA_OLLAMA_URL` or `OLLAMA_HOST` names another machine: the model
runs there only after you approve that address. A bare `decisions on` approves
nothing new. It lists the ignored settings in `approval.ignored` and prints the command that
approves them in `hint`. Until then, `fallback_reason` on a split fork names the ignored tier and
the same command.

Approvals are kept outside the repository, in `~/.cache/vistack/decision-approvals.json`, for one
project path and one switch file. `decisions off` suspends them, and the next `decisions on`
restores them. `--no-jev`, `--no-cloudflare`, or a loopback `--ollama-url` withdraws one. An
approvals file that another user owns or can write approves nothing.
A tier, model, or URL you name in an environment variable, or in a flag on `decision` or `serve`,
needs no approval.

`decisions on --jev --cloudflare --ollama-model clef-flash` writes those three fields. The
project owner can add the others:

```json
{
  "schema_version": 1,
  "enabled": true,
  "jev": true,
  "jev_model": "jev-latest",
  "cloudflare": true,
  "ollama_model": "clef-flash",
  "ollama_url": "http://127.0.0.1:11434",
  "ollama_keep_alive": "30m",
  "fallback": "jev",
  "consult": "split"
}
```

Those are all the keys the file takes. `fallback` is `none`, `jev`, or `cloudflare`, and `consult` is
`split` or `always`. Any other key is left over from a removed tier: it is ignored, and
`decisions on` or `decisions off` drops it when it rewrites the file. `"ollama_model":
"none"` turns the tier off and keeps the other fields. `decisions status` reports what will
actually run: the ladder, the interpreter, whether a Jev key is present or was refused, the
`cloudflare` block, the `ollama` block (`model`, `url`, `reachable`, `version`, `version_ok`, `installed`,
`decision_models`, `supported`, `loaded`, `missing`, `min_confidence`) with a `hint`, the
`approval` block (`approved`, `ignored`), `problem` when the settings cannot be used, the
`obsolete` block (`fields`, `env`), a top-level `hint`, and the fork tally from the
decision history. While the switch is on, `--probe` also sends one question to the Ollama
model. That call is local and free, unlike the billed Jev probe and the Cloudflare probe, which
spends Neurons.

Keep this file and `.codex/vistack/decision-history.jsonl` out of version control. An ignored
file is also the safest place for a developer-specific host model choice.

## Command API

Evaluate one decision from a JSON file or stdin:

```bash
python3 /path/to/vistack/scripts/vistack-decision.py decision grooming \
  --context /path/to/vistack/examples/laya/grooming.json \
  --backend auto
```

For interactive tool calls, add `--brief` to show a compact sharp decision while
keeping the full JSONL record. Split decisions retain the full response.

The supported decision types are:

`intake-analysis`, `grooming`, `playbook-selection`, `decomposition`, `tier-selection`,
`model-selection`, `dispatch-readiness`, `runtime-progress`, `verification`, `skill-improvement`,
`tool-selection`, `file-selection`, and `seat-model`. `DECISION_TYPES` in `laya/schema.py` is the
list. `tool-selection` and `file-selection` choose among options the caller lists in
`available_actions`, described by `task.tools` or `task.file_summaries`.

Tally the forks recorded in the history — per type, how many ran in code and who answered:

```bash
python3 /path/to/vistack/scripts/vistack-decision.py forks
```

For repeated orchestration events, keep the model resident:

```bash
python3 /path/to/vistack/scripts/vistack-decision.py serve --backend auto
```

The server loads the configured Ollama model before reading the first request, and the load
is not charged to the per-call timeout. A backend that fails twice in a row is skipped for 30
seconds, and `--consult always` skips it too. The CLI keeps that record in
`~/.cache/vistack/tier-outages.json`, so an outage costs one timeout per window, not one per
process. Only a server that cannot be reached, times out, or answers 429 or 5xx is recorded
there. A request the server rejects, such as an unknown model, counts in its own process alone.

Use `--timeout-ms` to bound a Jev call; the default is 2000 ms. The Ollama tier keeps its
own budget, `--ollama-timeout-ms`. A timeout returns the deterministic fallback. `0` sets no limit
on a Jev call, so use it only when the caller supplies its own process-level timeout. Ollama and
Cloudflare keep their own budgets.

The server reads one JSON request per line and writes one response per line. A request may
include an `id`; reusing that id makes history recording idempotent across retries. An id that
redaction changes gets `#` and a short hash, so ids that redact alike stay apart. `override` and
`outcome` take either form. The hash uses a random key private to this machine (`id-key.json` in
the cache folder), so the history file alone cannot confirm a guess at the original.

```json
{"id":"req-42","decision_type":"runtime-progress","context":{"task":{"request":"Finish the slice"},"current_state":{"phase":"implementing"}}}
```

## History and human overrides

The CLI records JSONL history in the host's state root by default:
`.claude/vistack/decision-history.jsonl` under Claude Code and
`.codex/vistack/decision-history.jsonl`. Pass `--history` for another location. A new history
file in a state root with no `.gitignore` gets one that lists it. Otherwise add the path to the
ignore rules yourself. New history files use owner-only permissions. Existing permissions and
earlier records remain unchanged. A symbolic link in the file's place is refused. A history that
cannot be written is reported in `outputs.history_error`, and the fork still gets its answer.

The engine filters credential fields and recognizable inline secrets in model state and
new history records, including free-text feedback. The boolean flags `credentials_missing`
and `credentials_expired` retain their values for FENCE 4. Keep personal data, secrets
and credentials out of requests, identifiers and evidence. Pattern matching cannot
recognize every secret. See `docs/guide/fork-questions.md` for command output handling.

The deck's Decisions tab shows this session's rows of every type from the Claude Code file,
beside the forks the deck asks itself ([deck decisions](deck-decisions.md)).

Decisions with generated IDs append without scanning existing history. Explicit
`--request-id` values still check history so a retried decision produces one event.

Record feedback without editing the skill:

```bash
VISTACK=/path/to/vistack/scripts/vistack-decision.py
python3 "$VISTACK" override dec_123 pause \
  --recommended-action continue \
  --reason "The lane reached a safe stop before the next irreversible step."
python3 "$VISTACK" outcome dec_123 completed --evidence test-output.txt
python3 "$VISTACK" feedback --history .codex/vistack/decision-history.jsonl
```

Use `override` when a human changes a recommendation, `outcome` when the lane finishes, and
`feedback` to find repeated overrides.

The `forks` command streams the history and keeps counters by decision type.
The `feedback` command builds the summary and proposals in one pass. It keeps the action
and type by decision ID to match overrides, including those recorded out of order. It never edits a
skill or playbook. A proposal must cite decision IDs and be applied as an explicit,
reviewable workflow change.

## Fallback and failure behavior

The engine returns the deterministic policy result when the configured refinement backends
are missing, cannot load, time out, return malformed output, fall below the confidence
threshold, or fail a safety gate. If configured, the order is opted-in Jev, opted-in Cloudflare, the local Ollama
model, then deterministic policy. The sidecar also converts malformed JSONL requests into an
error response and keeps serving subsequent requests.

Settings that cannot be used, such as a damaged switch file, turn every model tier off.
`fallback_reason` then starts with `settings:` and says what to fix.

viStack must continue when the sidecar is unavailable. A coordinator can omit the hook and
follow the existing playbook, state, ledger, and evidence contracts.

The model cannot create evidence. A verification recommendation of `accept` is rejected unless
captured artifacts cover every acceptance criterion. A parallelization recommendation is
rejected when the conflict matrix or dependency state says the lanes must serialize. A dispatch
recommendation is rejected when the brief, writable file list, dependency proof, or
verification command is missing.

## Leftover settings

Settings for decision tiers that no longer exist are ignored. `decisions status` lists leftover
switch-file keys under `obsolete.fields` and leftover `VISTACK_LAYA_` variables under
`obsolete.env`, with a top-level `hint` that says how to clear them. `decisions on` or
`decisions off` rewrites the file without them. A switch file that names an unsupported Ollama
model leaves the tier in the ladder as unavailable, and `ollama.hint` names
`decisions on --ollama-model clef-flash`.

The removed tiers' downloads are not removed for you. Delete them by hand when you no longer
need them: `~/.cache/vistack/clef-venv`, `~/.cache/vistack/laya-venv`, and the Clef and Laya
model folders in the Hugging Face cache (`~/.cache/huggingface/hub` unless `HF_HOME` or
`HF_HUB_CACHE` moves it). `ollama rm <tag>` removes a pulled Ollama model.

## Environment variables

A flag wins over the switch file, which wins over the variable. `VISTACK_LAYA_ENABLED=0` is the
exception: it beats the file.

| Variable | Meaning | Default |
|---|---|---|
| `VISTACK_LAYA_ENABLED` | `0`, `false`, or `off` forces the deterministic policy | on |
| `VISTACK_LAYA_JEV` | opt into Jev | off |
| `VISTACK_LAYA_JEV_MODEL` | Jev model | `jev-latest` |
| `VISTACK_LAYA_CLOUDFLARE` | opt into Workers AI | off |
| `VISTACK_LAYA_CLOUDFLARE_DAILY_NEURONS` | daily cap, 1 to 10000 | `9000` |
| `VISTACK_LAYA_CLOUDFLARE_TIMEOUT_MS` | Cloudflare budget | `5000` |
| `VISTACK_LAYA_OLLAMA_MODEL` | Ollama model tag, or `none` | none |
| `VISTACK_LAYA_OLLAMA_URL` | Ollama server | `OLLAMA_HOST`, then `http://127.0.0.1:11434` |
| `VISTACK_LAYA_OLLAMA_KEEP_ALIVE` | how long the model stays loaded | `30m` |
| `VISTACK_LAYA_OLLAMA_TIMEOUT_MS` | Ollama budget | `8000`, or `--timeout-ms` if larger |
| `VISTACK_LAYA_OLLAMA_MIN_CONFIDENCE` | Ollama answer floor | `0.85` |
| `VISTACK_LAYA_FALLBACK` | `none` keeps the primary tier only; `jev` or `cloudflare` also opts into that tier | every configured tier |
| `VISTACK_LAYA_CONSULT` | `split` or `always` | `split` |
| `VISTACK_LAYA_CACHE_DIR` | approvals, tier outages, Jev refusal record, Cloudflare ledger, and id key; an absolute path, since a relative one is ignored | `$XDG_CACHE_HOME/vistack`, else `~/.cache/vistack` |
| `VISTACK_HOST` | `claude` or `codex`: which state root | inferred from the shell |
