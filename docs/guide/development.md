# Develop viStack

## Verify a checkout

Run `scripts/verify.sh` with Node, Python 3 and a shell that can start local test servers
and inspect child processes. For deck checks, use a Claude CLI that lists `plugin test`
in `claude plugin --help`. If you have two versions, check `type -a claude` and put the
compatible directory first on `PATH`. Set `QA_VIDEO_PLAYWRIGHT` to a local Playwright
package with its matching Chromium build to include the browser tests.

For a focused check before the full suite, run

```sh
node scripts/check-playbooks.mjs --prompt-cost
python3 scripts/evaluate-laya.py --backend deterministic --check
```

The first command checks routes, references and skill and agent names. It lists estimated
tokens per contract, largest first. The second checks labelled decisions without calling
a hosted model. See [writing contracts](writing-contracts.md) for the distinction
between decision tests and prompt evaluation.

Verification compares the checkout with an installed Claude marketplace copy when present.
An installation mismatch means a new session may load different files. Inspect the diff
before using `scripts/sync-installed.sh`. It backs up the installation and refuses to delete
installed-only files by default.

| Variable | Default | Meaning |
|---|---|---|
| `VISTACK_INSTALLED` | `~/.claude/plugins/marketplaces/vistack` | the installed copy `verify.sh` compares and `sync-installed.sh` writes |
| `VISTACK_BACKUP_ROOT` | `~/.cache/vistack/installed-backups` | where `sync-installed.sh` backs the installed copy up |

`sync-installed.sh` also refuses an installed copy newer than the checkout. To pick up a local
change on Codex, reinstall with `codex plugin add vistack@vistack` and start a new thread.

## Versioning

Semver lives in [`.claude-plugin/plugin.json`](../../.claude-plugin/plugin.json). The Codex
manifest at [`.codex-plugin/plugin.json`](../../.codex-plugin/plugin.json) and the Grok
manifest at [`.grok-plugin/plugin.json`](../../.grok-plugin/plugin.json) carry the same release
version, and the README repeats it on its version line. `scripts/check-playbooks.mjs` fails
when any of them disagree.

| Bump | For |
|---|---|
| **patch** | wording, a clarified step, a fixed link, a better example |
| **minor** | a new playbook, a new principle, a new agent |
| **major** | a changed state-file or ledger schema |

Major is reserved for schema because `session-pickup` reads state files written by earlier
versions. Renaming a column or a key breaks the resume of every run in flight.

**One version bump per PR, in its own commit**, with the changed skills named in the body.
A bump bundled into a content commit makes it impossible to tell from the log which version
introduced which behaviour.
