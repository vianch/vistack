# QA lane contract

QA, screenshots, and QA videos always run in a `qa-verifier` lane dispatched in the
background, so other lanes keep moving while a preview is exercised. A step that captures
QA evidence, a reproduction video included, dispatches one.

- **One lane per PR per head SHA.** A newer head supersedes the older lane: cancel it, set
  its `status` to `superseded`, and record `qa-superseded`. A stale lane's result is never
  posted or accepted.
- **Dispatch after the preview is ready**, waiting on the head's preview through the
  external-state wake. The stall rule counts from dispatch, so a building preview never
  charges the lane.
- **Its own evidence directory, no worktree:**
  `<state-root>/qa/<slug>/<slice-or-pr>/<head7>/`. Lanes share no evidence path.
- **Playwright path.** The brief passes `--playwright` as the absolute path to the consuming
  repository's Playwright package, because the lane's working directory is its evidence
  directory under `<state-root>`, not the repository root.
- **`doctor` once per run.** The first QA lane is the pilot: it runs `qa-video.mjs doctor`
  before any other lane starts, and later briefs name its JSON so their lanes skip the
  install.
- **Shared resources serialize.** A shared QA tenant, login account, or mutable test event is
  a column in the conflict matrix (`skills/slice-plan/SKILL.md`); lanes that share one run
  in sequence. Posts to one PR serialize by the one-lane-per-PR rule.
- **A claimable shared environment.** Claim it through the repository's procedure. Hold one at
  a time per operator, take only a free one, never one someone else holds, and release it when
  QA passes, because other people queue for it. With none free the lane waits at the
  external-state interval (`skills/coordinate/SKILL.md`, Monitor) while CI and comments go on.
- **Ordering.** `health-check` and the advisor `done` checkpoint wait for the lane's
  completion, because both read its results table.
- **Writes.** The lane appends its `qa-scenario` rows single-line with `printf >>`
  (`docs/guide/ledger-format.md`). `<slug>.json` and the session record stay
  coordinator-only.
- **OTP.** A lane's OTP message is a wake: set its `qa.status` to `waiting-otp`. Once
  `<dir>/otp-request.json` in its evidence directory exists with no `answeredAt` or
  `timedOutAt`, ask the user in chat for the code in one line, write it to `<dir>/otp.txt`
  with the Write tool, never a shell command, and set `running`. A late code is not
  written, and a request whose `requestedAt` plus `timeoutSeconds` has passed is treated as
  timed out even when the file lacks `timedOutAt`, because a killed lane writes nothing.
  The ledger's only OTP row is the lane's `otp-requested`, which records the
  `waiting-otp` transition. A timeout is not a fence: the lane parks at `waiting-otp` and
  the next monitor pass re-dispatches it once the user answers. An unattended run logs in
  once while the user is present, which covers only a target that exists before the run;
  each per-PR preview parks at `waiting-otp` until the user answers
  (`skills/qa-verify/SKILL.md`, OTP handshake).
- **Record.** Dispatch is a `dispatched` row in its QA lane form
  (`docs/guide/ledger-format.md`). The drain writes the slice's `qa` status, then a
  `progress` or `defect-routed` row.
- **Codex.** The lane runs as `codex exec --ephemeral --sandbox workspace-write -C <lane dir>`,
  adding `--skip-git-repo-check` if the preselected evidence directory is outside Git.
  Pass absolute paths for `--playwright` and the credential file because neither resolves
  under `-C`. Network access inside that sandbox is unverified; when the lane cannot reach
  the target, the thread adopts the `qa-verifier` role with a `dispatched` row. The thread
  posts the results to the PR after the lane exits.

