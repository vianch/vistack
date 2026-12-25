# Workflow observer

The workflow observer is a dependency-free local HTML view of a run. It combines coordinator
state, agent slices, playbook and skill inventory, ledger evidence, the optional workflow graph,
and pull-request review threads in one screen.

This guide covers the live observer, which follows a run while it happens. For a static,
self-contained page about one job, such as the run report, see `skills/html-report/SKILL.md`.

## Start and stop it

The `vistack:visualizer` skill gives the same controls through `on`, `off`, and `status`.
From the viStack checkout:

```bash
node scripts/visualizer-server.mjs --enable
node scripts/visualizer-server.mjs --status
node scripts/visualizer-server.mjs --disable
```

Use the printed URL, normally `http://127.0.0.1:47319`. Bind to `127.0.0.1`, `localhost`
(normalized to IPv4) or `::1`. Supply the same `--repo`, `--host` and `--port` on each command.
Without `--repo`, the server observes the viStack checkout that holds the script, so add
`--repo /absolute/project/path` to observe another project. The page checks Host and browser
Origin. Local processes can still read the snapshot, so keep private material out of objectives,
fixtures and ledger entries.

`--enable` records the detached process and a shutdown key in a private temporary file.
`--status` reports the PID and clears a dead process record. `--disable` requests shutdown
of that instance. Stop a pre-upgrade server with its own dashboard before restarting.

Run it in the foreground while debugging:

```bash
node scripts/visualizer-server.mjs --serve --port 47319
```

Opening `visualizer/index.html` as a file gives a static view. Use the server URL for live
updates. Inside the page,
`HTML VIEW: ON/OFF` hides or shows the dashboard without stopping the server. `LIVE SYNC: ON/OFF`
pauses or resumes polling without stopping the server. `STOP SERVER` disables the active server
from the page.

## Data sources

The server reads these sources from the observed repository:

- `.claude/state/*.json` and `.codex/vistack/state/*.json` for runs and agent ownership
- matching `.tsv` files for the decision ledger
- `skills/*/SKILL.md` and `skills/vistack/playbooks/*.md` for the local inventory
- `flows.json` in the repository, then the matching folder under
  `~/.claude/workflow-docs/projects` (project name plus the first eight SHA-1 hex digits
  of its canonical path). An explicit `--flows` takes precedence.
- GitHub pull requests and review threads through the authenticated `gh` CLI

The observer skips linked state directories and files. It returns display fields from run
state, excluding the raw request and session IDs. Every five seconds the page asks for the
newest 40 ledger entries and the total count. Unchanged ledgers reuse their cached rows.

Concurrent requests share one refresh. Every 15 seconds at most, one GitHub query reads
the latest 30 PRs with up to 100 threads each. A longer thread list shows as unavailable.
The dashboard is a summary. For readiness, `python3 scripts/watch-pr.py --pr 42 --status-only`
follows all review pages and prints a verdict. Inspect that verdict even on exit 0. Where the
project has an approval check or a final-review check, pass `--approval-check <name>` and
`--final-review-check <name>` ([project setup](project-setup.md)), or an unmet one reads as
failing CI.
If GitHub is unavailable the rest of the page still works.

To use a known workflow graph or an offline PR fixture explicitly:

```bash
node scripts/visualizer-server.mjs --enable \
  --flows /path/to/flows.json \
  --pr-data /path/to/prs.json
```

Use `--offline` to prevent GitHub calls entirely.

## Environment variables

A flag wins over its variable.

| Variable | Flag | Default |
|---|---|---|
| `VISTACK_REPO_ROOT` | `--repo` | the viStack checkout |
| `VISTACK_VISUALIZER_HOST` | `--host` | `127.0.0.1` |
| `VISTACK_VISUALIZER_PORT` | `--port` | `47319` |
| `VISTACK_FLOWS` | `--flows` | `flows.json` lookup, above |
| `VISTACK_PR_DATA` | `--pr-data` | live `gh` data |

The PR fixture accepts either an array or this shape:

```json
{
  "pullRequests": [
    {
      "number": 42,
      "title": "Improve the review flow",
      "state": "OPEN",
      "isDraft": true,
      "url": "https://github.com/example/project/pull/42",
      "headRefName": "feature/review-flow",
      "baseRefName": "main",
      "comments": {
        "available": true,
        "addressed": 3,
        "unaddressed": 1,
        "threads": [
          { "addressed": true, "author": "reviewer" },
          { "addressed": false, "author": "maintainer" }
        ]
      }
    }
  ]
}
```

## What the page shows

- Run pulse and phase pipeline from intake through `merge-ready`
- Coordinator monitor status and every dispatched agent lane
- Active skill/playbook chips and the architecture columns from `flows.json`
- PR state, branch, update time, addressed review threads, and open threads
- The newest ledger decisions and evidence paths

## Architecture canvas

The Architecture panel uses the authored `components`, `categories`, and flow `steps` from
`flows.json` to render a dependency-free SVG canvas. It supports the same reader-friendly
progression as Archify: `MAP` for topology, `READ` for node context, and `FULL` for edge
labels. Use the diagram selector for Architecture, Workflow, Sequence, Data Flow, Lifecycle,
or Code Review views. Workflow-oriented types can trace a named route; Code Review scrolls to
the PR review monitor, where addressed and open threads are shown as a progress bar.

The canvas also provides light/dark themes, Signal Flow / Classic / Blueprint / Editorial
presets, node search, focus inspection, fit-to-canvas, and self-contained SVG export. These
controls are viewer-only; they do not edit the workflow source or project state.

The live overlay is built from the server snapshot rather than from guessed topology. It
surfaces the current run phase, active agent lanes, open review threads, and evidence count;
matching authored nodes and relationships pulse in the canvas. `PLAY STORY` cycles through the
named authored flows at a finite pace, and `PAUSE STORY` leaves the current route selected.

Review-thread resolution comes from GitHub's `isResolved` value. Fixture data uses the explicit
`addressed` field. A missing thread source is shown as unavailable, never as zero open comments.
