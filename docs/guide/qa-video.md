# QA evidence: screenshots and video

A QA pass ends with a results table, one row per assertion point. The screenshot taken at
that point decides pass or fail. Each browser scenario is also recorded as a video, so a
reviewer can see how the page reached that state: the transition, the order of events, the
timing. A video never turns a fail into a pass.

| Row field | Comes from |
|---|---|
| head | the short SHA of the commit the row was tested on |
| screenshot | `<scenario>-<step>.png`, captured at the end of the step |
| video | `<scenario>.mp4 @ 00:04-00:09`, with times read from the scenario's manifest |
| diff hunk | the `file:line` that made the scenario necessary |

The [`qa-video`](../../skills/qa-video/SKILL.md) skill does the recording. It runs the same way on
every host.

| Host | Runs it with |
|---|---|
| Claude Code | `node "${CLAUDE_PLUGIN_ROOT}/skills/qa-video/scripts/qa-video.mjs"` inside the plugin |
| Codex, Grok Build | the same script from the installed plugin path |
| OpenCode | the `vistack_qa_video` tool in `integrations/opencode/vistack.js` |

Run directly from a consuming project (the evidence directory is git-ignored). In a run, a
background QA lane does this, one per PR head, each in its own
`<state-root>/qa/<slug>/<slice-or-pr>/<head7>/` directory; `record` refuses a directory that
holds another head's evidence.

```bash
QA=/path/to/vistack/skills/qa-video/scripts/qa-video.mjs
DIR=.claude/state/qa/checkout-fix/321/abc1234
node "$QA" doctor
mkdir -p "$DIR" && cp /path/to/vistack/skills/qa-video/assets/scenario.example.mjs "$DIR/checkout.mjs"
node "$QA" record --scenario "$DIR/checkout.mjs" --out "$DIR" \
  --url https://preview.example.app --head abc1234 --title-card
node "$QA" finish --manifest "$DIR/checkout.manifest.json" --mp4 --sheet
node "$QA" check --manifest "$DIR/checkout.manifest.json"
```

| Command | Does | Needs |
|---|---|---|
| `doctor` | reports the Playwright it loaded, a real `recordVideo` probe, and what else this machine can produce | nothing |
| `login` | runs only the scenario's `login`, takes a one-time code through `otp.txt`, and saves the session to `auth.json` for `record --storage-state` | Playwright in the project, plus its browser |
| `record` | runs the scenario module, writes the `.webm`, one PNG per step, and the manifest | Playwright in the project, plus its browser |
| `finish` | writes `.vtt` and `.srt` captions, plus the MP4 fitted to 10 MB, GIF, screenshot slideshow, and contact sheet when asked | ffmpeg with libx264 for video outputs, ImageMagick for the sheet |
| `check` | validates the manifest, file signatures, step times, and the size budget | nothing |

The scenario module logs in through a separate context that is not recorded, so credentials
are never typed on camera. A login that asks for a one-time code pauses until the user types
the code into the session, once per run per target, and the saved session file stays under
the git-ignored state root. Credentials come from environment variables, never from
command-line arguments. Without ffmpeg the `.webm` is still produced, and the outputs that
need it are marked `skipped`.

The script is Node with no dependencies because Playwright is a Node package first, and a
project that uses it already has its browsers installed. Shelling out to ffmpeg and ImageMagick
with argument lists avoids the quoting bugs of a bash pipeline. Hand edits such as trimming,
speeding up, side-by-side before and after, and palette GIFs are in
[`skills/qa-video/references/ffmpeg-imagemagick.md`](../../skills/qa-video/references/ffmpeg-imagemagick.md).

The script also reads these environment variables. A flag wins over its variable.

| Variable | Flag | Meaning |
|---|---|---|
| `QA_VIDEO_PLAYWRIGHT` | `--playwright` | Playwright package path; else `node_modules` from the current directory up, `NODE_PATH`, and global installs |
| `QA_VIDEO_GLOBAL_MODULES` | | replaces the global module folders searched |
| `FFMPEG_PATH` | `--ffmpeg` | ffmpeg binary; else `PATH`, then `QA_VIDEO_TOOL_DIRS` |
| `QA_VIDEO_TOOL_DIRS` | | replaces the folders searched after `PATH` for ffmpeg and ImageMagick (by default `/opt/homebrew/bin`, `/usr/local/bin`, `/opt/local/bin`; none on Windows) |
