# Decision schema and types

What a caller sends, what comes back, and what the deterministic policy reads.
[Setup and switches](decision-engine.md) · [Model tiers](decision-tiers.md)

## Schema

`DecisionContext` has these fields:

```json
{
  "schema_version": "1",
  "decision_type": "grooming",
  "task": {
    "request": "Add the adapter",
    "acceptance_criteria": ["returns typed JSON"],
    "finish_condition": "unit tests pass"
  },
  "playbook": null,
  "current_state": {"phase": "planned"},
  "evidence": [{"kind": "test", "ref": "tests/laya.txt", "summary": "12 tests pass"}],
  "constraints": {"parallelizable": false},
  "history": [],
  "available_actions": []
}
```

Every response is a `Decision` with `decision_id`, `decision_type`, `action`, bounded
`confidence`, concise `rationale`, `evidence_considered`, `risks`, `required_evidence`,
`alternatives`, `change_conditions`, machine-readable `outputs`, probability data, backend,
and fallback metadata, and `fork`: `sharp` runs in code, `split` goes to the main session.
`authority` is always `advisory-only`.

### Outputs the ladder adds

- `outputs.backend_model` names the model that served a tier's settled answer: the response's
  own model name, else the one the backend asked for. `jev-latest` is unpinned, so this is the
  record of what ran.
- On a `deterministic-fallback`, `outputs.corroborated_by`, `outputs.dissent`, and
  `outputs.margins` record the tiers whose answer was valid and passed every gate except its
  confidence floor: the tiers that named the policy's action, the tiers that named another,
  and each tier's margin. The tier's note in `fallback_reason` ends `; agrees: <action>` or
  `; dissents: <action>`. A tier that was unavailable, malformed, or failed a gate appears in
  neither list. The action, confidence, and fork do not change: no held-out evidence shows
  that agreement under a floor is right more often than the policy alone.
- `outputs.declined` records a tier that answered its question's exit (`none`, `not-a-slice`,
  `ask`, `unclear`, `no-change`) at or above its floor, with `backend`, `question`, `answer`,
  and `confidence`. The fork stays split and no later tier is asked.
- `outputs.model_situation` on `model-selection` is the situation the model named
  (`pattern-copy`, `routine`, `judgment`); code maps it to step-down, keep, or step-up, and a
  move the role's band forbids keeps the default.
- `fallback_reason` carries why no tier settled the fork, or `not asked:` and why (a tier whose budget cannot carry the
  questions reads `<tier> unavailable: not asked: ...`), or `settings:` and what is
  wrong when the settings cannot be used; `risks` holds only the policy's own risks. Each tier
  has one part: `<tier> answered '<exit>' to <question> at N, so the main session decides`,
  `<tier> answered below its limit: ...`, `<tier> answered but was not used: ...` when a gate or
  an undecided reading set the answer aside, or `<tier> unavailable: ...` when it gave no usable
  answer. A tier only the project's switch file turns on reads `<tier> unavailable: not approved
  for this project` with the command that approves it.

### Inputs the deterministic policy reads

Routing scores word-boundary signals for each task class. The request, title, description, and
summary carry full weight; acceptance criteria, briefs, other task values, and text the request
quotes (double or curly quotes, backticks, or a fenced block) carry about a third, so a
criterion such as "no failures in the console" or a pasted prompt cannot reroute a feature.
When three or more classes score 1.0 or more, the request asks for several kinds of work and
its route drops to 0.6, a split fork. The playbook-selection decision reports
`outputs.route_source`: `state` (blocked, paused, or at QA), `handoff` (an explicit overnight
request, autopilot named as the run mode, independent PRs or tickets, or "unattended" with acceptance criteria or a
ticket reference), `signals`, or `default`. A model may not change a `state` or `handoff`
route, invent an unattended one, or change the route of a request that names an irreversible
action.

| Decision type | Optional fields | Effect |
|---|---|---|
| `grooming` | `task.open_questions`, `task.estimated_changed_lines` | Open questions return `needs-decision`; an estimate above 500 returns `split`. |
| `decomposition` | `task.slices[].files`, `task.slices[].depends_on`, `task.dependencies` | Overlapping slice files or a dependency return `sequence`; `outputs.shared_files` names the overlap. Textual estimates such as `"about 300"` are parsed. |
| `tier-selection` | `task.pattern`, `task.changes_data_shape`, `task.changes_public_contract`, `task.crosses_boundary`, `current_state.tier_mismatch` | A reported mismatch or a flag returns `complex`, sharp, with `outputs.role` `senior-implementer`. A named pattern returns `mechanical` with `implementer`, sharp, or `complex` when the request also names complex-tier work. Complex or mechanical terms in the request text alone return that tier at 0.60 as a split fork: a model may confirm it, and no model lowers complex-term work. A hand-back or a read-only role's brief has `outputs.slice_like` false and is never asked of a model. |
| `model-selection` | `task.role`, `task.estimated_changed_lines`, `task.writable_files`, `task.acceptance_criteria`, `task.pattern`, the three tier flags, `current_state.retries`, `constraints.host`; `task.model` and `task.effort` for a role with no agent file | Retries or a tier flag return `step-up`; a large job (over 300 lines, 10 files, or 8 acceptance criteria) with no cheaper signal returns `step-up`; size, pattern, and mechanical work together return `step-down`; anything weaker is split. `outputs.dispatch_model` and `outputs.dispatch_effort` are absolute, and `outputs.changed` says whether they differ from the frontmatter. Model selection, below, has the ladder and gates. |
| `seat-model` | `current_state.moment` (`run-start`, `plan`, `repeat`, `retry`, `run-end`), `seat`, `seat_prior`, `occurrence`, `seat_occurrence`, `retries`; `constraints.host`, `zdr`, `fable_available`; `playbook`, `task.role`, `task.architect`, the three tier flags | Seats, below. Always sharp. |
| `tool-selection`, `file-selection` | `available_actions` (required), `task.tools` or `task.file_summaries`, `current_state.failed_tools` or `failed_files` | One option, or a request that names exactly one option (a file by path or basename), is sharp. Anything else is split with the first unfailed option as a placeholder. The model sees each option with its credentials removed, and options that then read alike are numbered; `action` in the printed decision uses the same names. An option whose name or description is irreversible (merge, production deploy, data deletion) is never chosen in code or by a model. A fork with more than 9 candidates, or with a candidate the caller did not describe, is not asked of a model: `fallback_reason` starts `not asked:` and says why. `file-selection` returns `outputs.ranking` (`path`, `score`, best first); two files at the top level stay split (`outputs.ranking_tie`). |
| `runtime-progress` | `current_state.attempts`, `identical_results`, `unblock_exhausted`, `next_action`, `credentials_missing`, `credentials_expired`, `contract_ambiguity` | Each fence returns `escalate` with `outputs.fence` set to 1-4. Twenty attempts or three identical results is FENCE 1; an irreversible `next_action` such as a merge is FENCE 3. |
| `verification` | `evidence[].criterion`, `evidence[].status`, `evidence[].output` | `criterion` (1-based index or exact criterion text) covers that criterion only. Only `status` `pass`, `passed`, `ok`, `success`, `succeeded`, or `completed` passes, in any letter case. A failing status, a failing summary such as `3 tests failed` beside any status, or any other value such as `skipped` returns `request-evidence`; `outputs.unproven_evidence` names the last kind. `unavailable`, `unreachable`, and `blocked` return `block`. A blank `status` counts as none. When a `ref` repeats, its latest entry with a `status` or an `output` replaces the earlier ones, and a later entry with only a summary replaces nothing, so one command run for two criteria needs two refs. `outputs.uncovered_criteria` lists the gaps. An entry with `output` and no `status` splits at 0.60 once every criterion is covered and nothing failed (`outputs.judged_evidence`), and the ladder reads it as `docs/guide/fork-questions.md`, Done, describes. Output showing an unreached target returns `block`; cut or unsent output never accepts. |

Rationales name the matched terms or the missing fields, and `alternatives` names the
runner-up route when one matched.

Only a request for a page routes to `html-report`: building a chart
or board inside the product stays on its own route. "The overnight run" after of, about, or
from is a reference to a run, not an overnight handoff.

### Routing misses that remain

"how do I run autopilot" routes `autopilot-stack`; any bare `#N` is a ticket reference; the
overnight signal reads quoted text; a zero-margin tie stays sharp. The router's "groomed
ticket with no other signal is autopilot-stack" disagrees with the policy default, `feature`
at 0.62.

### Seats

`seat-model` answers which model the coordinator and advisor seats run: `opus` (both on Opus),
`fable-advisor` (Opus main session, Fable advisor), or `fable` (both on Fable). No other role
holds a seat. The answer is policy only, and `outputs.switch` lists the `/model` and `/advisor`
commands that apply it.

- A seat moves up at most one step per call. A repeat or two or more retries asks for `fable`;
  two or more structural signals (a heavy playbook, `architect`, a tier flag) ask for
  `fable-advisor`. The main seat moves only at `run-start` or `repeat`, with an `occurrence`.
- `run-end` returns the seats to `seat_prior`, or `opus`.
- On Codex, under zero data retention, or with `fable_available` false, both seats are `opus`.

### Model selection

Each agent file's `model` and `effort` are the role's default; `laya/model_selection.py` reads
them from the plugin's own `agents/`, never the working directory. A dispatch moves along a
closed ladder, least capable first: haiku·medium, sonnet·medium, sonnet·high, opus·medium,
opus·high, opus·xhigh. A frontmatter with no effort sits on its model's first rung. The
advisor runs Opus and is pinned, so it never moves.

| Role | Moves |
|---|---|
| `advisor`, `coordinator`, `design-runner`, `reviewer`, `senior-implementer` | never; the model is part of the contract, the runners and reviewers are compared on one model, and the complex tier is the top rung |
| `implementer`, `design-implementer` | effort only, within their own model: complex work changes owner through `tier-selection` and `tier-mismatch` |
| every other role, and a host type that names its own default | the whole ladder |

A step-up climbs `max(1, retries)` rungs, so each retry of a slice moves it one rung higher
without a new state-file field. On Codex the fork returns `keep`, because the thread runs one
model.

A wrong step-down costs a retry that outspends the saving, so the gates are asymmetric: only
retries and tier flags step up in code at high confidence, a step-down in code needs size,
pattern, and mechanical work together, and a model's step-down is rejected against any up
signal or below 0.85 confidence. A model may always keep the default or step up.

Measured 2026-10-27 on the 12 labelled `model-selection` scenarios: the deterministic policy
made 9 sharp, all right, and left 3 split. Hosted Jev settled none of the 3: its two
low-confidence answers stayed below the threshold, and it stepped a documentation lookup down
at 0.72 and 0.76 across two runs, which the 0.85 floor sends back to the main session.

## Integration points

Use the hook only when a choice affects the workflow path. The exact call and context at each
boundary are in `skills/laya-decision/SKILL.md`, Boundaries.

| viStack owner | Decision type | Deterministic authority |
|---|---|---|
| router and groomer | intake analysis, grooming | readiness fields and fence rules |
| router | playbook selection | the route table in `skills/vistack/SKILL.md` |
| planner | decomposition | 500-line limit, file ownership, conflict matrix |
| planner | tier selection | the tier rule in `agents/planner.md` |
| coordinator | model selection | the agent file's default model and effort, and the Dispatch rules in `skills/coordinate/SKILL.md` |
| coordinator | dispatch readiness, runtime progress | state transitions, dependencies, monitor and ledger rules |
| QA verifier | verification | captured artifacts tied to acceptance criteria |
| implementer, unblocker | tool selection, file selection | the slice's writable files and the fence rules |
| feedback review | skill improvement | explicit human review of historical patterns |

The caller validates the result before acting. A recommendation is not a permission to
dispatch, merge, push, deploy, delete, change secrets, or bypass a fence.

## Fork layer

Laya takes the forks that need no thinker, so the main session spends its reasoning where it
changes the outcome.

| Fork | Decision type |
|---|---|
| which playbook | `playbook-selection` |
| which file goes to which slice; serialize or parallelize | `decomposition` |
| which tier: mechanical or complex | `tier-selection` |
| which model and effort a dispatch runs on | `model-selection` |
| dispatch or hold | `dispatch-readiness` |
| retry, rescope, or stop | `runtime-progress` |
| accept or ask for more evidence | `verification` |
| which tool the next step uses | `tool-selection` |
| which file the next step opens or changes | `file-selection` |
| which model the coordinator and advisor seats run | `seat-model` |

Every `Decision` carries `fork`. It is **sharp** when the returned action is valid, its
confidence meets the configured threshold, and every safety gate accepts it, whether the
deterministic policy or a ladder tier produced it. A sharp fork is applied in code and its
decision id is recorded. Any other fork is **split**: the main session decides it and records
why. Judge a decision type sharp from held-out scenario precision and coverage, not from
confidence alone: `evaluate-laya.py` counts a wrong sharp fork as an error and a split fork
as a deferral.

Laya never calls the advisor. The advisor's three checkpoints — before a plan, on a
repeating error, before done — are not forks (`skills/advisor/SKILL.md`).

## Adding a decision type

1. Add the stable name and legal actions to `laya/schema.py`.
2. Add a policy function in `laya/policy_planning.py` or `laya/policy_running.py`, with evidence and safety conditions, and name it in `POLICIES` in `laya/policy.py`.
3. Add a typed question schema in `laya/questions.py` that passes `laya/tests/test_question_rules.py`, and name its action question in `ACTION_QUESTION`. The rules are in `docs/guide/fork-questions.md`.
4. Map the typed result in `laya/answers.py` and add a safety gate in `laya/gates.py`.
5. Add unit tests for valid, malformed, unavailable-runtime, low-confidence, and fence cases.
6. Add the integration owner and fallback rule to this document and the relevant role contract.

Keep execution in viStack. A new decision type is complete only when its deterministic
fallback and evidence predicate are independently testable.
