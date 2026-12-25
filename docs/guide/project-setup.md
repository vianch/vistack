# Use viStack in another project repository

viStack is **repo-agnostic**. Nothing in it hardcodes a repository, a branch name, a
reviewer team, or a service. Every run takes three inputs from the repo it runs in:

| Input | What it is |
|---|---|
| **base branch** | what PRs target, and what a diff is measured against |
| **reviewer team** | resolved by `requesting-reviewers` for that repo |
| **verification target** | the environment a QA scenario runs against |

## Carrying a PR to ready to merge

Four more inputs matter once a PR goes past draft
([`pr-to-merge`](../../skills/pr-to-merge/SKILL.md)). Name them in the project's own
instructions file.

| Input | What it is | When it is absent |
|---|---|---|
| **approval check** | the exact name of the check that counts approvals | the run reads it from the required checks and records it in `review_gates`; with no such check, it counts the required approvals |
| **final-review check** | the exact name of the required independent-review check | the run reads it from the required checks and records it; with no such requirement, no final review runs |
| **ticket board** | where the ticket is assigned and marked in progress | with no ticket, the ticket step is skipped and none is created |
| **QA credential file** | the path to the credentials QA logs in with | QA looks for the file named under Inputs in [`qa-verify`](../../skills/qa-verify/SKILL.md#inputs); when it is missing or unreadable, QA stops before login and asks for the path |

The two check names must match exactly. With a wrong approval-check name, the real check is
read as CI: while it is `pending` the PR reads `waiting`, and when it reports `fail` the watcher
says failing checks (exit 4). Only `details` says `approval check not found: <name>`. Compare
the name with the PR's checks and correct `review_gates` (`skills/coordinate/SKILL.md`,
Monitor).

## Before an unattended run

Before `autopilot-stack`, `autopilot-full`, or `overnight` will run in a new repo, that repo must provide:

1. **A QA environment recipe.** A per-PR preview is the best case; a claimable QA tenant works;
   a repo with neither has no way to produce behavioural evidence, and `autopilot-stack` will
   stop rather than accept a green build in its place.
2. **An approved credential procedure** for the target environment. Confirm its path is
   ignored before writing to it. A credential about to be written to a tracked file is
   FENCE 4.
3. **A lint command and a test command the implementer can run**, both green on the base
   branch before a run starts. A suite already red gives every slice the same false signal.

For scenario videos, the project also needs Playwright in its `node_modules` and its browser
installed (`npx playwright install chromium`). ffmpeg and ImageMagick are optional. Without
them the video stays a `.webm`, and `qa-video.mjs doctor` reports what is missing.

Also worth setting up once: `.claude/state/`, `.claude/worktrees/`, `.codex/vistack/state/`,
and `.codex/vistack/worktrees/` in `.gitignore`. The coordinator checks them before the first
run.

**Anything outside the project's organization and approved repositories is out of scope by
design.** No remote, clone, fetch, submodule, or vendored copy leaves that realm — see
[`keep-origins-in-realm`](../../skills/keep-origins-in-realm/SKILL.md). A pattern from
outside gets authored, not copied.
