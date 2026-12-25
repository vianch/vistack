# ![viStack](docs/assets/vistack.svg)

viStack is a workflow plugin for coding agents. Give it a ticket or describe a bug.
It picks a playbook, assigns the work and checks the result against your acceptance
criteria. You get **pull requests with tests and QA evidence, carried to ready to
merge**. Each opens as a draft and goes to reviewers once QA and CI pass. You decide
whether to merge.

[Install](#install) · [Try a request](#usage) · [How it works](#how-it-works) ·
[Follow a run](#follow-a-run) · [Guides](#what-it-gives-you) · [Troubleshooting](#troubleshooting)

**Version:** `0.42.0`

## Install

Choose [Claude Code](#claude-code), [Codex](#codex), [Grok Build or OpenCode](#grok-build-and-opencode).
Try `usage` for a checklist and a sample prompt without changing your project.

### Claude Code

In Claude Code 2.1.275 or later, install directly from the repository.

```text
/plugin install vistack --marketplace vianch/vistack
```

If your version lacks `--marketplace`, use
`/plugin marketplace add https://github.com/vianch/viStack` once, then
`/plugin install vistack`.

Run `/reload-plugins`, check that `/plugin` lists viStack as enabled, then try this.

```text
/vistack:vistack usage
```

### Codex

Run these commands in a terminal. If `codex plugin marketplace list` already includes
`vistack`, skip the first command.

```sh
codex plugin marketplace add https://github.com/vianch/viStack
codex plugin add vistack@vistack
codex plugin list
```

Check that viStack is enabled, then try this in a **new Codex thread**.

```text
$vistack:vistack usage
```

Codex runs the same playbooks in the thread, adopting the role that owns each step.
See the [Codex guide](docs/guide/codex.md) for local installs and background work.

### Grok Build and OpenCode

- **[Grok Build](docs/guide/grok-opencode.md#grok-build)** uses a marketplace entry pinned
  to a published commit. The guide covers generating the entry and installing after acceptance.
- **[OpenCode](docs/guide/grok-opencode.md#opencode)** loads the skills you link into
  its skills directory. Add the [bridge](integrations/opencode/README.md) for decisions and QA video.

## Usage

Describe the problem. Use **Done means** to specify a check and **Keep** to name
behavior that must stay the same. The examples below use Claude Code.
In Codex, replace `/vistack:vistack` with `$vistack:vistack`.

### A bug, with a reproduction required

```text
/vistack:vistack Fix mobile filters.
The dialog fills the entire screen.

Done means a bottom sheet at 375 px,
a regression test and a screenshot
from the PR preview.
Keep the centered dialog at 1024 px.
```

![At 375 px, replace the full-screen filter with a bottom sheet. At 1024 px, keep the centered dialog.](docs/assets/modal-checks.svg)

The [bug-fix playbook](skills/vistack/playbooks/bug-fix.md) requires a reproduction
before any fix. If viStack cannot reproduce the failure, it reports what it tried and
stops. After a fix, QA replays the steps on the PR preview and checks the desktop
layout too. [See sample results for both checks](#qa-evidence-screenshots-and-video).

### A read-only investigation

```text
/vistack:vistack Investigate filters.
Which components open the dialog?
No code changes.

Done means a list of callers with
file and line references, layout
breakpoints and test coverage gaps.
```

An [investigation](skills/vistack/playbooks/investigation.md) leaves the code unchanged
and creates no branch or PR. If the work has an existing issue, viStack posts the
findings and recommendation there.

### Sticky mode

Follow-ups continue the open playbook. Say `usage: resuming` for help without losing
your place. Say `pause` to save a checkpoint or `new task` to start a different playbook.
If viStack cannot derive a finish condition from your request or ticket, it asks before
starting unattended work.

<details>
<summary>Equivalent entrypoints and optional Claude Code aliases</summary>

### Equivalent entrypoints

Replace the final `vistack` in either command with `run`, `orchestrator` or
`coordinator`. For example, `/vistack:run` and `$vistack:run` use the
[same router](skills/vistack/SKILL.md) as the full names.

#### Bare-name aliases (Claude Code)

Preview short names such as `/qa-video` with `/vistack:aliases install --dry-run`.
Run `/vistack:aliases install` to write them under `~/.claude/skills/`, then
`/reload-skills`. Check them with `/vistack:aliases status`.

Aliases can shadow another plugin's command across projects. Built-ins like `/run`
stay reserved by default. Read the [alias options](commands/aliases.md) before using
`--replace`. Rerun the install after updates.

</details>

## How it works

### A groomed ticket, run unattended

Suppose a search service already supports saved searches and alerts. One ticket adds
a save button and an email template. Replace the issue number with your ticket and
check the [project setup](#reuse-in-another-project-repository) first.

```text
/vistack:vistack Run #41 unattended.

Done means a saved search survives
reload and the alert email links
back to the same results.
Verify both on the PR previews.
Keep existing search URLs working.
```

![The plan splits into search UI and alerts. Drafts 42 and 43 each go through QA and an audit before the coordinator reports both results.](docs/assets/autopilot.svg)

1. **Plan the work.** The [router](skills/vistack/SKILL.md) selects
   [`autopilot-stack`](skills/vistack/playbooks/autopilot-stack.md) for a groomed ticket.
   The analyst traces affected code. The planner assigns each change its own files and checks.
2. **Build each change.** Each active change gets a separate Git worktree. Independent
   changes can run in parallel on Claude Code. Changes that share files wait their turn.
   Codex handles worktree edits sequentially.
3. **Open drafts as checks pass.** The search UI can enter QA while the email template
   is still in progress. Each draft gets verified against its own commit and preview.
   The [health check](agents/health-check.md) compares the evidence with the
   acceptance criteria and sends failures back to the owner.
4. **Carry each PR to ready to merge.** When QA, CI and the audit pass, the PR is marked
   ready and reviewers are requested. The run fixes and answers review threads, conversation
   comments and review summaries, then waits for approvals ([gates](skills/pr-to-merge/SKILL.md#gates)).
5. **Review the results.** The coordinator reports each PR as ready to merge or waiting on
   a named person, with evidence and unresolved issues. Every unattended run and every run
   with multiple changes produces an [HTML report](docs/guide/usage.md#reports-and-pages)
   under `<state-root>/reports/`.
   **viStack never merges.**

<a name="a-long-run-reported-at-a-phase-boundary"></a>
<a name="an-overnight-run"></a>

[Read an interim update](docs/guide/examples.md#a-long-run-reported-at-a-phase-boundary)
or [hand off work overnight](docs/guide/examples.md#an-overnight-run).

## QA evidence (screenshots and video)

QA derives scenarios from the diff. Each result links a specific check to the changed
code, a screenshot and, for browser scenarios, a segment of the recording.
For the filter example, two rows might look like this.

| Open filters | Expected and observed | Screenshot and video chapter |
| --- | --- | --- |
| 375 px | Bottom sheet | `filters-phone.png` at 00:02 to 00:05 |
| 1024 px | Centered dialog | `filters-desktop.png` at 00:06 to 00:09 |

The screenshot determines whether the check passes. The video shows how the page got
there. A missing screenshot fails the check. A missing video needs a recorded reason.
A new commit gets a separate evidence directory.

<a name="a-qa-pass-with-video"></a>

[Run QA on a PR](docs/guide/examples.md#a-qa-pass-with-video) ·
[Record a scenario by hand](docs/guide/examples.md#record-a-browser-scenario) ·
[Recorder commands](docs/guide/qa-video.md) ·
[Attach evidence to GitHub](docs/guide/github-attachments.md)

## Reuse in another project repository

Before handing off a ticket, check the base branch, reviewer team and
[approved repositories](skills/keep-origins-in-realm/SKILL.md). Confirm the project has
all three [prerequisites](docs/guide/project-setup.md). The same guide lists what
[carrying a PR to merge](docs/guide/project-setup.md#carrying-a-pr-to-ready-to-merge) reads,
such as the exact name of the approval check.

- Lint and test commands that pass on the base branch.
- A PR preview or an approved QA environment running the exact commit.
- An approved credential procedure with secrets kept out of Git.

For browser recordings, install the project's Playwright package and matching Chromium
build. Playwright records WebM. MP4 needs ffmpeg with libx264, and contact sheets need
ImageMagick. Check that Git ignores the host's state and worktree directories.

- Claude Code uses `.claude/state/` and `.claude/worktrees/`.
- Codex uses `.codex/vistack/state/` and `.codex/vistack/worktrees/`.

### Limits

Each PR covers [one concern and at most 500 changed lines](skills/one-concern-per-pr/SKILL.md)
when it opens, excluding lockfiles and generated files. Larger changes become a chain of PRs.
`maintenance`, `crash-hunt` and `improve` PRs stay drafts for you to judge. Only the first two
kinds get reviewers. [Merging and approving](skills/vistack/SKILL.md#merge-boundary) stay with a
person.
For a one-line copy edit, planning and auditing can cost more than the edit itself.

[Four conditions](skills/autonomy-has-fences/SKILL.md) pause an unattended run.

1. A blocker persists after retries.
2. An ambiguous requirement affects acceptance criteria or a public contract.
3. An action is irreversible.
4. Credentials are missing, expired or about to enter a tracked file, or a production key
   would have to be created.

## Follow a run

### Workflow observer

The [local observer](docs/guide/visualizer.md) shows the active phase, who owns each
change, and which review threads need attention. In this sample run, both drafts are
open, QA is in progress, and one review thread still needs a reply.

![Workflow observer showing the saved-searches run in QA, two agent lanes, two open PRs and one open review thread.](docs/assets/observer.png)

From the viStack checkout, point the observer at your project and open the local URL it
prints. Add `--offline` to skip GitHub queries. To show sample PR counts while offline,
supply a [fixture with `--pr-data`](docs/guide/visualizer.md#data-sources).

```sh
node scripts/visualizer-server.mjs \
  --enable --repo /path/to/project
```

Use the same path with `--status` or `--disable` in place of `--enable`. The
[visualizer skill](skills/visualizer/SKILL.md) also accepts `on`, `status` and `off`.

### Resuming

Say `pause` or `stop` to [save a checkpoint](skills/vistack/playbooks/pause-safely.md).
viStack commits work in progress, pushes branches when permitted, releases shared
resources and returns a resume command.

If the session is alive, reattach to the coordinator. If it ended, start on the
**same host** and use the run name from the checkpoint. For the example above, enter
`/vistack:vistack session-pickup saved-searches` or
`$vistack:vistack session-pickup saved-searches`.

[Session pickup](skills/vistack/playbooks/session-pickup.md) compares the plan in
`<slug>.json` and the [decision ledger](docs/guide/ledger-format.md) in `<slug>.tsv`
with branches, worktrees and PRs. It resumes at the first unfinished step.

## What it gives you

<a name="a-report-or-diagram"></a>
<a name="nightly-routines"></a>

### Playbooks

Each [playbook](docs/guide/catalog.md#playbooks) is an ordered checklist. You can
[run a queue of independent PRs](skills/vistack/playbooks/autopilot-full.md),
[make a report](docs/guide/examples.md#a-report-or-diagram) or
[schedule maintenance](docs/guide/overnight.md#nightly-routines).
The [usage guide](docs/guide/usage.md) covers steering a run and asking another
coding agent for a second opinion.

### Agents

The [coordinator](skills/coordinate/SKILL.md) tracks state and assigns work.
[Role descriptions](docs/guide/catalog.md#agents) explain who investigates, writes
code, captures evidence and reviews the result. The [host adapter](skills/vistack/references/host-adapters.md)
defines which roles can run concurrently.

### Principles

The router reads the [principles index](skills/vistack/principles/index.md) before
matching a request. For example, [evidence over inference](skills/evidence-over-inference/SKILL.md)
requires a captured result before a check can pass.

### Specialist skills

Browse [skills by task](docs/guide/catalog.md#specialist-skills) for design work, review,
handoffs and repository maintenance. For your own branch or PR, ask to
[take it to merge](docs/guide/usage.md#take-a-pr-to-merge). For another author's PR, ask for
**feedback without posting** if you want to read the findings privately. A
[review request](skills/review-pr/SKILL.md) posts a GitHub comment review by default.

### Local decision engine

Laya checks choices such as whether two changes can run together. The default policy
runs locally with Python 3.11+ and requires no model download. Optional hosted tiers
send redacted decision data to TypeSafe or Cloudflare. Ollama runs locally.
The [decision guide](docs/guide/decision-engine.md) covers setup, overrides and
fallbacks. Check status with `/vistack:decisions-status` in Claude Code or run
`python3 /path/to/vistack/scripts/vistack-decision.py decisions status` in your project.

<a name="deck-an-in-session-pane-claude-code"></a>

### Deck (Claude Code)

Open `/deck` to see agent activity, costs, changes and decisions beside the conversation.
Use `/deck flow` for run state and worktrees. The [deck guide](docs/guide/deck.md)
explains how to set the repository scope for PR listings and lazygit.

### Review watch

**Enabling [review watch](docs/guide/review-watch.md) lets viStack post under your
GitHub account.** Every 30 minutes it checks review requests and mentions in the
configured repositories. It can post comments and replies. Approvals, change requests
and thread resolution stay with you. Use `/vistack:review-watch on` to start it,
`status` to check it and `off` to stop it. Without the deck, start it again in
each session.

## Update guide

**From 0.42.0, a run acts further under your GitHub account.** It marks its PRs ready,
requests reviewers and replies on review threads and PR comments. `keep it a draft` and
`ask before replying` turn that off. Runs already in flight keep the permissions they recorded,
and a state file with none keeps its PRs as drafts. Merging and
approving stay with a person.

Before the first real run, read one PR that has an unresolved review thread, because the new
review query has not run against a live repository. From your project, run
`python3 /path/to/vistack/scripts/watch-pr.py --pr <n> --status-only` and check its verdict
against the PR.

After updating, run `decisions on` once with `--jev`, `--cloudflare` or `--ollama-url <url>` in
each project whose switch file turns that tier on. A tier your own environment turns on, such as
with `VISTACK_LAYA_JEV=1`, needs no approval.

### Update an existing Claude Code installation

Run `claude plugin update vistack` in a terminal or `/plugin update vistack` in
Claude Code. Restart the session, then check `claude plugin details vistack`.
If you use short aliases, rerun `/vistack:aliases install`.

### Update an existing Codex installation

```sh
codex plugin marketplace upgrade vistack
codex plugin add vistack@vistack
codex plugin list
```

Start a new thread. See [local development](docs/guide/codex.md#update) if you
installed from a checkout.

### Uninstall

- In Claude Code, remove any aliases with `/vistack:aliases uninstall` before running
  `/plugin uninstall vistack`.
- For Codex, run `codex plugin remove vistack@vistack` in a terminal.

Check leftover worktrees for unpushed commits before cleanup. Keep the state files
and ledger if you need to reconstruct a run.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Claude Code cannot find viStack | Check the [marketplace name](.claude-plugin/marketplace.json), run `/plugin` and enable viStack. Reload plugins and try `/vistack:vistack usage`. |
| Codex does not pick up the skill | Confirm `codex plugin list` shows viStack enabled and try `$vistack:vistack usage` in a new thread. |
| The run keeps asking what to do | Give it a test, screenshot or count that would prove the task is done. |
| Two changes need the same file | Pause and check [file ownership and dependencies](skills/slice-plan/SKILL.md) before resuming. |
| QA cannot log in | Confirm the preview is ready and matches the PR commit. Check the approved login procedure and any one-time code request. |
| Browser recording or MP4 export fails | Check [recorder diagnostics](docs/guide/examples.md#record-a-browser-scenario) for browser and encoder requirements. |

See [common mistakes](docs/guide/common-mistakes.md) for more examples.

## Verify a checkout

From the viStack checkout, run the repository checks with Node.js, Python 3 and a
shell that can start local test servers and inspect child processes.

```sh
scripts/verify.sh
```

The script checks routes and references, runs Python and Node tests, validates the
deck when a compatible Claude CLI is present, and compares the checkout with the
installed Claude marketplace copy when present. Set `QA_VIDEO_PLAYWRIGHT` to a local
Playwright package with a matching Chromium build for browser tests. Inspect any
installation differences before using [the sync script](scripts/sync-installed.sh).

<a name="host-integrations"></a>

### Host manifests

The [Claude Code](.claude-plugin/plugin.json), [Codex](.codex-plugin/plugin.json)
and [Grok Build](.grok-plugin/plugin.json) versions must match the README.
[OpenCode](integrations/opencode/vistack.js) follows the checkout.

[Development guide](docs/guide/development.md) ·
[Writing and testing contracts](docs/guide/writing-contracts.md) ·
[Release versioning](CLAUDE.md#versioning) · [Back to install](#install)
