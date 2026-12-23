import { atom, update } from 'claude-code'

import { fromRuns } from '../lib/monitor-sources'
import { realmParts } from '../lib/realm'
import { gitdirOf, headBranch, lastLedgerRow, parsePrSearch, parseRun, prSearchArgs } from '../lib/workflow'
import { DEFAULTS } from './defaults'
import { listDir, readText } from './host'
import { reviseMonitors } from './monitors'
import { isGitAllowed, realmNow, session } from './session'

import type { EngineInterface as Dollar } from 'claude-code'
import type { DeckRun, DeckWorktree } from '../../types'

const prs = atom({ plugin: 'vistack', key: 'prs' } as const, DEFAULTS.prs)
const workflow = atom({ plugin: 'vistack', key: 'workflow' } as const, DEFAULTS.workflow)

// The person's open PRs across the realm owner's repositories, whatever the checkout's origin.
export async function refreshPrs($: Dollar): Promise<void> {
  const at = await $.clock.now()
  const { realm } = realmNow()
  const parts = realmParts(realm)

  if (parts === null) {
    await update($, prs, () => ({
      checkedAt: at,
      items: [],
      state: 'off' as const,
      ...(realm === '' ? {} : { reason: `${realm} names no owner: use host/owner, e.g. github.com/your-org` }),
    }))

    return
  }
  await update($, prs, current => ({ ...current, state: 'loading' as const }))
  try {
    const search = (qualifier: 'user' | 'org') => $.process.run(prSearchArgs(parts, qualifier), { cwd: session.cwd, timeoutMs: 20_000 })
    const asUser = await search('user')
    // `user:` can refuse an organization; `org:` is tried once before giving up.
    const ran = asUser.exitCode === 0 ? asUser : await search('org')
    const reason = ran.stderr.trim().split('\n')[0] || 'gh failed'

    await update($, prs, () =>
      ran.exitCode === 0
        ? { checkedAt: at, items: parsePrSearch(ran.stdout), state: 'ok' as const }
        : { checkedAt: at, items: [], reason, state: 'error' as const },
    )
  } catch (error) {
    await update($, prs, () => ({ checkedAt: at, items: [], reason: String(error), state: 'error' as const }))
  }
}

// The branch a checkout is on, read from its HEAD file: no git process runs.
async function branchOf($: Dollar, dir: string): Promise<string | undefined> {
  const dotGit = `${dir}/.git`
  const pointer = await readText($, dotGit)
  const gitdir = pointer === null ? dotGit : gitdirOf(pointer)

  if (gitdir === undefined) {
    return undefined
  }

  const head = await readText($, `${gitdir.startsWith('/') ? gitdir : `${dir}/${gitdir}`}/HEAD`)

  return head === null ? undefined : headBranch(head)
}

export async function refreshWorkflow($: Dollar): Promise<void> {
  const at = await $.clock.now()
  const repo = await $.session.repo().catch(() => null)

  session.remote = repo?.remote ?? null

  const repoRoot = repo?.root ?? session.cwd
  const runs: DeckRun[] = []

  for (const stateRoot of [`${session.cwd}/.claude/state`, `${session.cwd}/.codex/vistack/state`]) {
    const entries = await listDir($, stateRoot)

    for (const entry of entries.filter(one => one.kind === 'file' && one.name.endsWith('.json'))) {
      const slug = entry.name.replace(/\.json$/, '')
      const source = await readText($, `${stateRoot}/${entry.name}`)
      const run = source === null ? null : parseRun(slug, stateRoot, source)

      if (run === null || (run.slices.length === 0 && run.playbook === undefined)) {
        continue
      }

      const ledger = await readText($, `${stateRoot}/${slug}.tsv`)
      const last = ledger === null ? undefined : lastLedgerRow(ledger)

      runs.push(last === undefined ? run : { ...run, lastLedger: last })
    }
  }

  const worktrees: DeckWorktree[] = []

  for (const treeRoot of [`${session.cwd}/.claude/worktrees`, `${session.cwd}/.codex/vistack/worktrees`]) {
    for (const entry of (await listDir($, treeRoot)).filter(one => one.kind === 'dir')) {
      const path = `${treeRoot}/${entry.name}`
      const branch = await branchOf($, path)

      worktrees.push({ name: entry.name, path, ...(branch === undefined ? {} : { branch }) })
    }
  }

  const branch = await branchOf($, repoRoot)

  await update($, workflow, () => ({
    checkedAt: at,
    cwd: session.cwd,
    isInRealm: isGitAllowed(),
    repoRoot,
    runs,
    worktrees,
    ...(branch === undefined ? {} : { branch }),
    ...(session.remote === null ? {} : { remote: session.remote }),
  }))
  await reviseMonitors($, list => fromRuns(list, runs, at))
}
