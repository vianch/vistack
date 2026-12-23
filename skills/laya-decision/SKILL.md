---
name: laya-decision
description: "Use the optional local Laya decision engine for typed advisory recommendations while viStack remains authoritative for routing, execution, state, and evidence."
---

# laya-decision

Use typed recommendations only when a choice affects the run. The router, coordinator,
conflict matrix, fences and evidence gates remain authoritative. A sharp answer meets the
threshold and safety gates. Apply it under the owning rule. Decide a split yourself and
record why. Forks never go to the advisor. Changing thresholds requires the held-out
evaluation in `docs/guide/fork-questions.md`.

Setup, commands and JSONL are in `docs/guide/decision-engine.md`, decision types in
`docs/guide/decision-schema.md`, model tiers in `docs/guide/decision-tiers.md`.

## Boundaries

Call once per boundary in the consuming repository, with your plugin root for
`CLAUDE_PLUGIN_ROOT`. Set `type` from the table. Pipe JSON on stdin to keep user text out of
shell commands.

```sh
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/vistack-decision.py" decision "$type" --backend auto --brief < context.json
```

Send `"metadata": {"source": "main-session"}` and only the listed context. Use the original
`task.request`. Exclude secrets and personal data before submission.

| Boundary | Decision type | Context | Existing authority |
|---|---|---|---|
| intake playbook, before grooming | `intake-analysis` | `task.request` | readiness fields and FENCE 2 |
| intake playbook, grooming | `grooming` | `task.request`, `task.acceptance_criteria`, `task.finish_condition`, `task.open_questions` | readiness fields and FENCE 2 |
| router Step 2, before the match | `playbook-selection` | `task.request`; `current_state.phase` on a resumed run | the route table in `skills/vistack/SKILL.md` and the matched playbook |
| after `slice-plan` | `decomposition` | `task.request`, `task.slices` (each with `files` and `depends_on`), `task.estimated_changed_lines` | file ownership, conflict matrix, and the 500-line limit |
| a slice with no planner tier | `tier-selection` | Dispatch rules in `skills/coordinate/SKILL.md` | the planner's tier rule |
| each dispatch | `model-selection` | Dispatch rules in `skills/coordinate/SKILL.md` | the agent file's default model and effort |
| before each `dispatched` ledger row | `dispatch-readiness` | `task.brief`, `task.acceptance_criteria`, `task.verification_command`, `task.writable_files`, `task.dependencies`, `current_state.dependencies_satisfied` | coordinator state, dependencies, and the conflict matrix |
| each monitor pass | `runtime-progress` | `current_state.phase`, `attempts`, `identical_results`, `stalled`, `blockers` | the stall rule, `unblock`, and the fences |
| before merge-ready | `verification` | `task.acceptance_criteria`, one `evidence` entry per artifact with a distinct `ref` (`kind`, `ref`, `criterion`, and either `status` (only `pass`, `passed`, `ok`, `success`, `succeeded`, or `completed` passes) or `output`: the command's output captured after the last change; code keeps its last 60 lines and 2,000 characters and scrubs secret-shaped text before any model sees it; a passing read of a cut excerpt never accepts) | captured artifacts tied to each acceptance criterion |
| after a `correction-recorded` row | `skill-improvement` | `task.request` (the correction text), `current_state.human_overrides`, `current_state.repeated_pattern`; the caller is the per-correction pass in `skills/improve/SKILL.md` | explicit human review; no automatic skill edits |
| a step inside a slice | `tool-selection`, `file-selection` | `available_actions` (at most 9), each candidate described in `task.tools` or `task.file_summaries`; `task.request` carries the step | the slice's writable files and the fences |

Skip tool and file selection without explicit candidates. Describe every option. A missing
description or tenth option leaves the fork split without a model call.

## Calling it

Read `fork` even with `--brief`, which drops diagnostics only for sharp answers. Use
`serve` for repeated calls. The CLI records full decisions for the deck. Never pass
`--no-history`. Put each returned decision id in the relevant ledger row. A failure,
timeout or skipped call leaves the existing rule in force. The deck marks missing calls
`never asked`. Use `override`, `outcome` and `feedback` for corrections and proposals.

## The ladder

Deterministic policy runs first. Only split answers try opted-in tiers in order.

1. Hosted Jev at TypeSafe via `decisions on --jev` or `VISTACK_LAYA_JEV=1`.
2. Cloudflare Workers AI `@cf/cloudflare/clef-flash` via `--cloudflare` or
   `VISTACK_LAYA_CLOUDFLARE=1`. Requires `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`.
   Floor 0.85, daily cap 9,000 Neurons by default. Skip at the cap.
3. Local Ollama via `--ollama-model clef-flash` or `VISTACK_LAYA_OLLAMA_MODEL`. Floor 0.85.

Credentials and `decisions on` alone never opt into cloud use. Hosted tiers receive
redacted state including evidence excerpts. Scrubbing misses personal data and some
passphrases. On refusal, timeout, invalid output, low confidence or failed gates, try the
next tier and finally return the deterministic split.

## Switches

`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/vistack-decision.py" decisions off` disables
refinement for the consuming project, `decisions on` restores it, and `decisions status`
inspects it. `/vistack:decisions-on` asks whether the local Ollama `clef-flash` model runs
after the cloud tiers, and pulls it when the user picks it. `--jev`, `--cloudflare`, and an
`--ollama-url` off this machine are the user's approval, so pass one only when the user asked
for it. A bare `decisions on` ignores hosted settings the project file names, and its
`ollama_model` when `OLLAMA_HOST` is another machine, and prints the approving command in
`hint`: show it, and do not run it unasked. Use `--disable-laya` for a single request or
`VISTACK_LAYA_ENABLED=0` for the current environment. These controls leave the deterministic
viStack policy active.

## Authority

A recommendation is input to the existing rule, never permission to act. Never use model
output to merge, force-push, deploy, delete data, change secrets, bypass a fence or an
explicit human decision, or invent evidence.
