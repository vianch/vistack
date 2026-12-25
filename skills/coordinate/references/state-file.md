# State file

`<state-root>/<slug>.json` is the run's resume point, keyed by slice, and the coordinator
updates it on every transition.

```json
{
  "slug": "21510-progressbar",
  "issue": "https://github.com/ORG/REPO/issues/123",
  "playbook": "autopilot-stack",
  "mode": "unattended",
  "objective": "Replace the two Loader call sites with ProgressBar",
  "request": "use one progressbar for both loader spots. done = 0/50/100 work, tests pass. keep loader looks",
  "request_enhanced": "Want: one ProgressBar used by both Loader call sites. Done means: it renders at 0%, 50%, 100%; suite green. Keep: Loader consumers' visual output.",
  "finish_condition": "ProgressBar renders at 0/50/100%; two call sites use it; suite green",
  "unchanged": "Existing Loader consumers keep their current visual output",
  "permissions": "Commit and push slice branches. Carry each PR to ready to merge under the pr-to-merge grant. Withdrawn: none. Do not merge.",
  "escape_hatch": "Stop with a blocker dossier after the bounded unblock loop",
  "base_branch": "main",
  "review_gates": {"approval": "required-approvals", "final_review": null},
  "glossary": {"layout": "single", "files": ["GLOSSARY.md"], "adr_dir": "docs/adr"},
  "host": "claude-code",
  "coordinator_session_id": "session_011xyz",
  "monitor": {
    "interval": "self-paced",
    "mechanism": "/loop /vistack:vistack babysit <slug>",
    "owner": "session_011xyz",
    "status": "active",
    "last_pass_at": null,
    "last_progress_at": null
  },
  "slices": {
    "primitive": {
      "agent": "implementer",
      "model": "sonnet",
      "session_id": "session_011abc",
      "worktree": ".claude/worktrees/21510-progressbar-primitive",
      "branch": "user/issue-progressbar-primitive",
      "pr": null,
      "phase": "planned",
      "blockers": [],
      "retries": 0,
      "qa": {
        "agent": "qa-verifier",
        "session_id": "session_011ghi",
        "background": true,
        "head": "abc1234",
        "evidence_dir": ".claude/state/qa/21510-progressbar/primitive/abc1234/",
        "status": "running"
      },
      "review": {
        "qa_head": null,
        "ready_at": null,
        "approved_head": null,
        "relook_asked_head": null,
        "final_review_head": null,
        "round": 0,
        "awaiting": null,
        "comments_seen_at": null,
        "comments_awaiting": []
      }
    }
  }
}
```

The fields are additive to the existing schema, so pickup reads older runs, and an update
preserves every key it does not know. `glossary` is optional and additive; its values
are in `skills/understanding-with-docs/references/glossary-check.md`.

`request_enhanced` is present only when the request was rewritten. Pickup can use
`request` alone.

`permissions` holds the grant in `skills/pr-to-merge/SKILL.md`, the one gate when only one was
asked for, and what the user withdrew. Pickup never widens it, so a run recorded with "Leave
PRs as drafts" keeps its PRs as drafts, and so does an existing file with no `permissions`,
until the operator says otherwise.

`review_gates` is optional. `approval` and `final_review` hold the exact names of the project's
approval check and final-review check, or `null` when the repository has none.

## Slice fields

`phase` is one of `planned`, `dispatched`, `implementing`, `pr-open`, `qa`, `audit`,
`merge-ready`, `blocked`, or `paused`. A PR that is ready for review stays in `audit` until it
is `merge-ready`, whose two meanings are in `skills/coordinate/SKILL.md`, Exit.

`blockers[]` holds one `{ "summary", "attempts", "last_evidence" }` object per open blocker.

`qa` is the slice's current QA lane. Its `status` is one of `waiting-preview`, `running`,
`waiting-otp`, `passed`, `failed`, or `superseded`. `waiting-otp` means the lane's login is
waiting on the one-time code the user receives, or timed out waiting and the lane awaits
re-dispatch once the user answers (`skills/qa-verify/SKILL.md`, OTP handshake). A run with no
slices, such as `qa-verification`, keys the lane by PR number under a run-level `qa` object. A
lane waiting for a free shared environment is `waiting-preview` too.

`review` is optional and says where the PR is in the gates of `skills/pr-to-merge/SKILL.md`.
When it is absent, no gate after the draft has passed.

| Field | Meaning |
|---|---|
| `qa_head` | The last head QA passed on, counting a rerun of only the affected scenarios. `qa.head` is the head the current lane tests. |
| `ready_at` | ISO-8601 UTC time the PR was marked ready, or `null` while it is a draft. |
| `approved_head` | The oldest head among the approvals that count, so a later push shows as a difference, or `null` when the approval check passed with none. |
| `relook_asked_head` | Optional. The head an approver was last asked to look again on, so the same change is not asked about twice. |
| `final_review_head` | The head the final review passed on, or answered `skipped` on. |
| `round` | Comment rounds pushed so far. |
| `awaiting` | `null` while the run has the next move, `approval` when only an approval is missing, `answer` when a reviewer's or the operator's reply is, a second look after requested changes included, or `hold` when something outside the PR is. |
| `comments_seen_at` | Optional. ISO-8601 UTC time, ending in `Z`, up to which every comment on this PR is handled or listed in `comments_awaiting`. Take it before the read. The watcher gets it as this PR's `--comments-seen` pair. |
| `comments_awaiting` | Optional. URLs of the comments, line threads included, whose reply waits on the operator. The mark moves past them, so an open question neither holds up other work nor gets lost. A URL leaves the list when the reply is posted, or when the operator says to leave it or answers it on the PR (`skills/coordinate/SKILL.md`, Monitor). |

## Monitor fields

| Field | Meaning |
|---|---|
| `interval` | The wake cadence: `self-paced`, or the fixed interval such as `10m` when self-pacing is unavailable. |
| `mechanism` | What runs the monitor: the `/loop` command, the host's recurring task, the `watch-pr.py` command on a host with no recurring monitor or while every PR left waits only on an approval, or `headless-session` for a headless scheduled run, where the session is its own monitor. |
| `owner` | The session id of the coordinator holding the monitor. Pickup reclaims it by writing its own. |
| `status` | `active` while the monitor runs, `stopped` after the terminal pass or a pause. A persisted `active` is a claim that Startup invariant in `skills/coordinate/SKILL.md` verifies. |
| `last_pass_at` | ISO-8601 UTC time of the last monitor pass, clean passes included. |
| `last_progress_at` | ISO-8601 UTC time of the last pass that saw a `progress` event (`docs/guide/ledger-format.md`), or `null` before the first. |
