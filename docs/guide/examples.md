# Run examples

[Back to viStack](../../README.md) · [Usage](usage.md) · [Playbooks and roles](catalog.md)

Use these prompts in Claude Code. For Codex, replace `/vistack:vistack` with
`$vistack:vistack`. Replace sample links and paths with your own.

## A QA pass with video

```text
/vistack:vistack Run QA on https://github.com/ORG/REPO/pull/321.
Done means the filter opens as a bottom sheet at 375 px and a
centered dialog at 1024 px. Capture both states on this PR's preview
and include the recording in the results.
```

The [QA playbook](../../skills/vistack/playbooks/qa-verification.md) checks the preview
against the PR head before login. The verifier derives scenarios from the diff, captures
each assertion and posts the results with [attachments](github-attachments.md).
If a check fails, its owner gets the failure and the evidence.

To adapt the two checks, download the [editable QA diagram](../assets/filter-qa.excalidraw)
and open it in Excalidraw. Each column pairs a viewport with the expected layout
and screenshot filename.

## Record a browser scenario

For a manual run, start in the project you want to test. Set `PLUGIN` to the absolute
path to viStack and `PW` to that project's Playwright package. Use the actual PR head,
a fresh output directory and a URL you verified serves that commit. The example uses the
Claude Code state root. In Codex use `.codex/vistack/state/`.

```sh
PLUGIN=/absolute/path/to/vistack
PW="$PWD/node_modules/playwright"
QA="$PLUGIN/skills/qa-video/scripts/qa-video.mjs"
HEAD_SHA=abc1234
PREVIEW=https://preview.example.app
DIR=".claude/state/qa/checkout-fix/321/$HEAD_SHA"
node "$QA" doctor --playwright "$PW"
```

Confirm `doctor` reports a successful recording and that Git ignores the output
directory. Copy the [example scenario](../../skills/qa-video/assets/scenario.example.mjs)
once, before editing it.

```sh
mkdir -p "$DIR"
cp -n "$PLUGIN/skills/qa-video/assets/scenario.example.mjs" "$DIR/checkout.mjs"
```

Adapt `checkout.mjs` to the target's login, selectors and expected results. Put each
assertion in its own `step`. The example includes a login and a one-time code prompt.
Use the [unrecorded login procedure](../../skills/qa-video/SKILL.md#login-and-otp).
Keep credentials out of command arguments and tracked files.

```sh
node "$QA" record --playwright "$PW" --scenario "$DIR/checkout.mjs" \
  --out "$DIR" --url "$PREVIEW" --head "$HEAD_SHA" --title-card
node "$QA" finish --manifest "$DIR/checkout.manifest.json" --mp4 --sheet
node "$QA" check --manifest "$DIR/checkout.manifest.json"
```

Read the result for each step and inspect the screenshots. `check` verifies file
signatures, times and size limits. It cannot tell whether the screen looks right.
Use the manifest's times when citing chapters.

| Symptom | What to check |
| --- | --- |
| `doctor` reports a missing browser | Match the Playwright package and Chromium revision in [the diagnostics](../../skills/qa-video/SKILL.md#doctor). Run `npx playwright install chromium` in the project. |
| Only WebM was produced | Install ffmpeg with libx264 for MP4, or ImageMagick for the contact sheet, then repeat `finish`. |
| MP4 exceeds the attachment budget | Split the scenario or attach the slideshow or contact sheet. See [video editing commands](../../skills/qa-video/references/ffmpeg-imagemagick.md). |
| `record` refuses the directory | Use a separate directory for each PR head. Preserve the evidence for the previous commit. |

## A report or diagram

```text
/vistack:vistack Make an HTML timeline of the login incident from
the ledger and linked PRs. Done means one page with every state
change in order and a source link on each entry.
```

The [report playbook](../../skills/vistack/playbooks/html-report.md) produces a
self-contained page under `<state-root>/reports/`. When requested during an open
run, a report about that run leaves the active step unchanged.

## An overnight run

```text
/vistack:vistack I am going to bed. Migrate all callers to the new
parser in a fresh worktree. Done means zero old callers, passing
parser fixtures and removal of the old API. Keep output unchanged.
Commit and push the work branches. Do not merge or deploy.
If retries run out, stop and report the attempts and their results.
```

The [overnight playbook](../../skills/vistack/playbooks/overnight.md) records
permissions, the stopping condition and how the host will wake the monitor. The permissions
include marking PRs ready and replying to review threads unless the request
[holds that back](overnight.md#the-overnight-handoff).
Check that the monitor is alive before leaving. The [morning audit](overnight.md#the-morning-audit)
uses the ledger to tell you what advanced and what the run discarded.

### Nightly routines

```text
Install the nightly crash-hunt and maintenance routines for
~/dev/my-app on Claude Code.
```

This request schedules runs for the named repository. The defaults are 01:30 daily for
crash hunting and 06:00 on weekdays for maintenance. Each run can open at most one
draft. Check [prerequisites, schedules and removal](overnight.md#nightly-routines)
before installing.

## A long run, reported at a phase boundary

```text
/vistack:vistack Consolidate the stack for issue #456 into the
fewest reviewable PRs. Done means each PR builds on the previous
one, the stack applies cleanly to main and CI passes on every PR.
Keep the existing screenshots. You may rebuild and push the work
branches, close absorbed PRs with a link to their replacement and
request fresh reviews. Leave the PRs in draft. Do not merge.
```

Here is an abbreviated example of an **interim** update. The numbers and endpoints
are illustrative. The report distinguishes a successful test rerun from the full
set of required checks.

> **Changed.** Consolidated 26 PRs into nine drafts, linked the 17 closed PRs to
> their replacements and kept all 38 screenshots. Five changes need a fresh review.
>
> | Drafts | Latest checks | Review |
> | --- | --- | --- |
> | #101 | Green | Four approvals |
> | #102 to #104 | Green | Re-review requested |
> | #105 and #106 | Running | Re-review requested |
> | #107 to #109 | Running | Awaiting first review |
>
> **Evidence.** End-to-end reruns passed on all nine branches. On the top preview,
> the cart returned 201 before the add-on sheet opened. The sheet showed six times.
> Choosing a time loaded three ticket types, all at zero. Add stayed disabled until
> a quantity was selected.
>
> **Waiting.** The shared GitHub rate limit resets at 12:45 UTC. Five PRs still have
> checks in progress.
>
> **Next.** Refresh the stack links after the reset, check outstanding CI results
> and attach the screenshots to the QA report.

The example grants specific branch and PR actions, and keeps the PRs as drafts because it
says so. Without that line the run would carry them on to ready to merge. The
[merge boundary](../../skills/vistack/SKILL.md#merge-boundary) leaves approval and
merging to the human reviewer.
