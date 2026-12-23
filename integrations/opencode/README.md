# OpenCode integration

OpenCode loads JavaScript or TypeScript plugins from `.opencode/plugins/` or from an npm
package. The bridge in `integrations/opencode/vistack.js` exposes three tools:

- `vistack_decision` calls the local typed decision API.
- `vistack_decisions_toggle` runs `decisions on`, `decisions off`, or `decisions status` for
  the current project. With `action` set to `on`, the optional `ollama_model` argument
  (`clef-flash` or `none`) is passed as `--ollama-model`. `on` also loads the Ollama model,
  about 7 s cold, so its call may take that long. `on` takes no hosted flag, so it cannot
  approve Jev, Cloudflare, or a remote Ollama URL. The user runs the command that `hint` shows.
- `vistack_qa_video` runs the QA video script (`skills/qa-video/scripts/qa-video.mjs`) with
  `command` (`doctor`, `login`, `record`, `finish`, or `check`) and `args_json`, a JSON array of
  CLI arguments. Pass credentials through the environment, never in `args_json`. A step failure
  returns the JSON report instead of an error, so the agent can cite it. `login` blocks the
  conversation until you write the one-time code to `<out>/otp.txt` yourself, and fails when no
  code arrives within `--otp-timeout` (300 s by default). The bridge stops `login` and `record`
  after 15 minutes.

Copy the bridge into the consuming project, and set `VISTACK_ROOT` to the absolute path of the
viStack checkout before you start OpenCode:

```bash
mkdir -p .opencode/plugins
cp /path/to/vistack/integrations/opencode/vistack.js .opencode/plugins/vistack.js
export VISTACK_ROOT=/path/to/vistack
```

Copy the bridge again after you update viStack: its scripts run from the checkout, but the copied
file does not change with it.

The bridge runs the Python helper, the `laya/` package, and `skills/qa-video/` from that
checkout, never from the consuming project. When `VISTACK_ROOT` is unset, is a relative path,
or has no `scripts/vistack-decision.py`, every tool call fails with an error that names it.
Only a bridge that runs from the viStack checkout itself, for example through a link, finds the
checkout without `VISTACK_ROOT`. A link also needs `@opencode-ai/plugin` to resolve from the
checkout, which has no `node_modules`, so prefer the copy.

The QA video tool also needs Playwright in the project's `node_modules`.

The bridge stores the toggle at `.codex/vistack/decisions.json` in the consuming project; a
`laya.json` written there before 0.23.0 is read once and replaced.

OpenCode will load the file at startup. The bridge uses Node/Bun built-ins and the official
`@opencode-ai/plugin` helper. It starts the Python helper per tool call, so the deterministic
fallback remains available even when Ollama is not running. It waits up to 96 s for the helper:
every decision model at its default time limit, one retry each, and a cold Ollama load. Raising
`VISTACK_LAYA_CLOUDFLARE_TIMEOUT_MS` or `VISTACK_LAYA_OLLAMA_TIMEOUT_MS` raises that limit too.
Use the Python JSONL server separately when repeated decisions should reuse one engine.

The bridge is advisory. It does not grant permission to dispatch, merge, deploy, change
secrets, delete data, or bypass viStack fences.
