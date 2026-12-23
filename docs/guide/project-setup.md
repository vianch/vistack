# Use viStack in another project repository

viStack is **repo-agnostic**. Nothing in it hardcodes a repository, a branch name, a
reviewer team, or a service. Three inputs come from the repo it runs in:

| Input | What it is |
|---|---|
| **base branch** | what PRs target, and what a diff is measured against |
| **reviewer team** | resolved by `requesting-reviewers` for that repo |
| **verification target** | the environment a QA scenario runs against |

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
