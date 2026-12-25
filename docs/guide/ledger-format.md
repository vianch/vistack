# Ledger format

Two files per run live under the host's resolved state root and are git-ignored. The state
file is where the run is. The ledger is how it got there.

A decision without a ledger row did not happen.

## `<state-root>/<slug>.tsv` - the decision ledger

Tab-separated, append-only, seven columns, no header row.

```
ts	phase	slice	decision	reason	evidence	result
```

| Column | Contents | Rules |
|---|---|---|
| `ts` | ISO-8601 UTC | `2026-09-02T14:31:07Z`. Sortable, unambiguous. |
| `phase` | the phase the decision was made in | `planned` `dispatched` `implementing` `pr-open` `qa` `audit` `merge-ready` `blocked` `paused` |
| `slice` | slice name, or `—` for a run-level decision | matches the key in the state file exactly |
| `decision` | what was decided, in a verb phrase | lowercase, kebab, from the vocabulary below |
| `reason` | why | one clause. Not a restatement of the decision. |
| `evidence` | what makes it checkable | `file:line`, a command, a PR link, a screenshot path, an exit code |
| `result` | what happened | `ok` `failed` `skipped` `blocked` `void` `reconciled` |

Tabs separate columns, so **no literal tab inside a field**. A newline inside a field is
escaped `\n`. A field with no applicable value is `—`, never blank.

### The `decision` vocabulary

Free text is allowed, but these carry meaning elsewhere in the plugin:

| `decision` | Written by | Means |
|---|---|---|
| `playbook-matched` | router | which playbook owns the run |
| `prompt-enhanced` | `coordinator` | `skills/prompt-enhancer/SKILL.md` rewrote the request or a brief; `reason` says what changed and what is missing, `evidence` where the original and enhanced text are kept |
| `step-skipped` | any | a playbook step stayed in the list and was not run — `reason` is required |
| `sliced` | `planner` | the slice list exists |
| `candidate-ranked` | `analyst`, through the `coordinator` | one row per ranked candidate of a `maintenance` or `crash-hunt` pick; `result` is `ok` for the pick and `skipped` for the rest, `reason` is the score or the exclusion, `evidence` is the `file:line` |
| `matrix-built` | `planner` | the conflict matrix exists; dispatch may begin |
| `dispatched` | `coordinator` | an agent is running on a slice; on Codex, the thread adopted the role, and `reason` names the role and tier, plus the model, effort, and `model-selection` decision id when the dispatch left its frontmatter default. A QA lane's `reason` reads `qa lane, background, head <sha7>` and its `evidence` is the lane's evidence directory |
| `qa-superseded` | `coordinator` | a newer PR head cancelled a running QA lane; `evidence` is the new head SHA |
| `serialized` | `coordinator` | a slice waited on another because they share a file |
| `pr-opened` | `pr-author` | draft PR exists and is linked |
| `marked-ready` | `pr-author` | the PR went from draft to ready for review and reviewers were requested, by the project's skill or by the repository's approval check; `reason` names the QA, CI, health-check, and advisor results it rests on, `evidence` is the PR link and the head SHA |
| `review-round` | `coordinator` | one comment round ended in at most one push; `reason` is `round <n>: <a> fixed, <b> answered, <c> for the operator`, `evidence` is the pushed commit, or the thread and comment links when nothing was pushed |
| `final-review` | `coordinator` | the project's required independent review ran on the final head; `reason` is `passed`, `blocked: <what>`, or `skipped: <why>`, `evidence` is the review link and the head SHA, and `result` is `ok`, `failed`, or `skipped` to match |
| `after-merge` | `coordinator` | one step after the human merged; `reason` starts with `production`, `ticket`, `requester`, or `worktree`, `evidence` is the build and merge commit, the post, the draft, or the removed path, and `result` is `blocked` when production cannot be seen |
| `monitor-pass` | `babysit` | recurring pass inspected every agent PR and run invariant |
| `monitor-started` | `coordinator` | exactly one review monitor was started and verified for the current coordinator session |
| `stack-split` | `stack-split` | a diff became a chain |
| `qa-scenario` | `qa-verifier` | one scenario ran; `result` is its pass/fail; `evidence` lists its screenshots and its video, or `no video: <reason>`. Parallel lanes append these single-line (Appending, below) |
| `otp-requested` | `qa-verifier` (on Codex, the thread) | a lane's login asked the user for a one-time code; `reason` is the target, `evidence` the `otp-request.json` path, never the code; `result` is `ok` when the code was consumed, `blocked` on timeout |
| `attempt` | `unblocker` | one blocker attempt; `reason` is the hypothesis |
| `root-cause-fixed` | `unblocker` | the cause was found and fixed |
| `escalated` | any | a fence was hit; `reason` names which of the four |
| `defect-routed` | `health-check` | a defect went back to its owning slice |
| `workaround` | `implementer` | a symptom treatment was accepted as a decision |
| `reconciled` | `session-pickup` | the state file diverged from reality and was corrected |
| `paused` | `pause-safely` | the slice was parked at a safe point |
| `progress` | any execution role | a committed change, captured artifact, check delta, or completed unit moved the predicate |
| `monitor-restarted` | `coordinate` or `session-pickup` | the prior monitor was not live and one new owner was established |
| `queue-item-added` | `autopilot-full` | an independent item entered the queue after reconciliation |
| `discarded` | any execution role | a change was reverted because its evidence did not improve the predicate |
| `advisor-consulted` | main session or `coordinator` | the advisor reviewed a checkpoint; `reason` is `plan`, `repeat`, or `done` |
| `advisor-unavailable` | any | a checkpoint ran with no advisor; `result` is `skipped` |
| `tier-escalated` | `coordinator` | a mechanical slice was re-dispatched to `senior-implementer` after `tier-mismatch` |
| `design-synthesized` | `architect` | the synthesized design and its rationale exist; `evidence` is the rationale path |
| `interrogated` | `interrogate` | a multi-reviewer verdict exists; `evidence` is the verdict path |
| `report-rendered` | `coordinator` | a page was written; `evidence` is its path |
| `report-published` | `coordinator` | a Claude artifact exists; `evidence` is its URL |
| `deviation` | any execution role | work departed from the plan or spec; `reason` says what and why |
| `pilot-passed` | `coordinator` | the pilot lane's first side effect proved the brief |
| `failure-triaged` | any execution role | a failing check was classified caused-by-diff, pre-existing, or flaky, with evidence |
| `correction-recorded` | main session (`improve`, per-correction pass) | the operator corrected how an agent works mid-run; `reason` is `<class-key>: <the mistake>`, `evidence` the turn; with no run open the row goes to `<state-root>/corrections.tsv` |
| `rule-enforced` | `improve` | a new check failed on a recorded past mistake and passed on the fix; `reason` starts with the class key, `evidence` is the command and both outputs |
| `review-posted` | main session (`review-pr`) | one COMMENT review went out on another author's PR inside an open run; `reason` is `N comments on <owner>/<repo>#<n>`, `evidence` the review URL, `result` `skipped` when nothing went out |

### Worked rows

```
2026-09-02T14:22:01Z	planned	—	playbook-matched	groomed ticket, unattended run requested	https://github.com/ORG/REPO/issues/123	ok
2026-09-02T14:25:03Z	planned	swap-account	serialized	shares components/index.ts with primitive; starts from its branch	slice-plan matrix cell A×B	ok
2026-09-02T14:51:18Z	implementing	primitive	step-skipped	no Figma source for this slice, so step 4 of design-implementation does not apply	playbook step retained in task list	skipped
2026-09-02T15:07:12Z	implementing	primitive	root-cause-fixed	value was destructured but never applied to the element	ProgressBar.tsx:34, bun test -> 12 passed	ok
2026-09-02T15:19:55Z	pr-open	primitive	pr-opened	118 lines, one concern, draft	https://github.com/ORG/REPO/pull/456	ok
2026-09-02T15:24:30Z	qa	primitive	dispatched	qa lane, background, head abc1234	.claude/state/qa/21510-progressbar/primitive/abc1234/	ok
2026-09-02T16:04:02Z	blocked	swap-events	escalated	FENCE 1 — 3 consecutive attempts, identical evidence	unblock dossier in ledger rows 14-16	blocked
```

### Reading it

- The **last row per slice** is that slice's real phase. The state file records intent; the
  ledger records what happened, and after a crash they disagree.
- A `void` result means an attempt broke a rule — skipped a test, loosened a type — and was
  reverted. It does not count against the blocker budget.
- `step-skipped` with an empty `reason` is a malformed row. The whole point of the row is
  the reason.

### Appending

```bash
LEDGER="<state-root>/${SLUG}.tsv"
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$PHASE" "$SLICE" \
  "$DECISION" "$REASON" "$EVIDENCE" "$RESULT" >> "$LEDGER"
```

`printf` with explicit `\t`, never `echo` with typed tabs — a typed tab is an autocomplete
away from being spaces, and a ledger with spaces where tabs should be parses as one column.

Background QA lanes append to the same ledger while the coordinator works. One `printf >>`
per row keeps each row a single short append. The state file is different: it is
read-modify-write, so only the coordinator writes it.

## `<state-root>/<slug>.json` - the state file

Where the run is now. Full schema and an example: `skills/coordinate/references/state-file.md`.

Written on **every** transition, in this order: state file → ledger row → status comment.
Any other order loses the run if the session dies between two of them.

Keyed by slice. Per slice: `agent` · `model` · `session_id` · `worktree` · `branch` · `pr` ·
`phase` · `blockers[]` · `retries`, and optionally `qa` and `review`. Run-level: `slug` ·
`issue` · `playbook` · `finish_condition` · `unchanged` · `base_branch` ·
`coordinator_session_id`. New optional run fields may include `mode`, `objective`,
`permissions`, `escape_hatch`, `host`, `review_gates`, and monitor progress timestamps. Pickup
preserves unknown fields.

## Schema changes

A change to either shape is a **major** version bump in `.claude-plugin/plugin.json`, because
`session-pickup` reads state files written by earlier versions. The bump rules are in
`CLAUDE.md`, Versioning.

## Never in either file

Credentials, tokens, session cookies, or the contents of `_private/`. Both files are
git-ignored, and neither is a reason to relax that.
