import { atom, read, update } from 'claude-code'

import { headArgs, mergeNumstat, numstatArgs, parseHead, parsePreview, parseStatus, previewArgs, statusArgs as gitStatusArgs } from '../lib/git'
import { launchPlan, lazygitMarker, pickLauncher } from '../lib/launch'
import { DEFAULTS } from './defaults'
import { PROCESS_TIMEOUT_MS, firstLine } from './host'
import { LAUNCHERS, isGitAllowed, realmNow, session } from './session'

import type { EngineInterface as Dollar } from 'claude-code'
import type { DeckGit, DeckGitFile } from '../../types'

const git = atom({ plugin: 'vistack', key: 'git' } as const, DEFAULTS.git)
const lazygit = atom({ plugin: 'vistack', key: 'lazygit' } as const, DEFAULTS.lazygit)
const workflow = atom({ plugin: 'vistack', key: 'workflow' } as const, DEFAULTS.workflow)

// Read-only git, inside the realm only: status, both numstats and HEAD. The open preview stays.
export async function refreshGit($: Dollar): Promise<void> {
  const readAt = await $.clock.now()
  const { realm } = realmNow()
  const root = (await read($, workflow))?.repoRoot ?? session.cwd
  const run = (argv: string[]) => $.process.run(argv, { cwd: root, timeoutMs: PROCESS_TIMEOUT_MS })
  const fail = async (state: DeckGit['state'], reason: string): Promise<void> => {
    await update($, git, () => ({ files: [], readAt, reason, state }))
  }

  if (!isGitAllowed()) {
    return fail(realm === '' ? 'off' : 'out-of-realm', realm === '' ? 'no Git realm set' : 'origin outside the realm')
  }
  try {
    const status = await run(gitStatusArgs(root))

    if (status.exitCode !== 0) {
      return fail('error', firstLine(status.stderr, `git status exited ${status.exitCode}`))
    }

    const [staged, unstaged, head] = [await run(numstatArgs(root, true)), await run(numstatArgs(root, false)), await run(headArgs(root))]
    const { files, ...branch } = parseStatus(status.stdout)

    await update($, git, current => ({
      ...branch,
      files: mergeNumstat(files, staged.stdout, unstaged.stdout),
      head: head.exitCode === 0 ? parseHead(head.stdout) : undefined,
      preview: current?.preview,
      readAt,
      state: 'ok' as const,
    }))
  } catch (error) {
    await fail('error', String(error))
  }
}

// A second press on the shown file closes its preview.
export async function previewGit($: Dollar, path: string, area: DeckGitFile['area']): Promise<void> {
  const shown = (await read($, git))?.preview
  const root = (await read($, workflow))?.repoRoot ?? session.cwd

  if ((shown?.path === path && shown.area === area) || !isGitAllowed()) {
    await update($, git, current => (current === null ? current : { ...current, preview: undefined }))

    return
  }

  const ran = await $.process
    .run(previewArgs(root, path, area), { cwd: root, timeoutMs: PROCESS_TIMEOUT_MS })
    .catch((error: unknown) => ({ exitCode: -1, stderr: String(error), stdout: '' }))
  // `diff --no-index` exits 1 whenever the files differ, which an untracked file always does.
  const isRead = ran.exitCode === 0 || (area === 'untracked' && ran.exitCode === 1)
  const preview = isRead ? parsePreview(ran.stdout) : { isTruncated: false, lines: [firstLine(ran.stderr, `git diff exited ${ran.exitCode}`)] }

  await update($, git, current => (current === null ? current : { ...current, preview: { area, path, ...preview } }))
}

export async function checkLazygit($: Dollar): Promise<void> {
  const state = await read($, lazygit)

  if (!state.isOpen) {
    return
  }

  const ran = await $.process.run(['pgrep', '-f', lazygitMarker(session.cwd)], { timeoutMs: 5000 }).catch(() => null)

  if (ran !== null && ran.exitCode === 1) {
    await update($, lazygit, () => ({ isOpen: false }))
  }
}

export async function toggleLazygit($: Dollar): Promise<void> {
  if (!isGitAllowed()) {
    $.ui.toast(
      realmNow().realm === '' ? 'Set your Git realm in Settings (9) to use lazygit here.' : 'lazygit is off: origin is outside the realm.',
    )

    return
  }

  const state = await read($, lazygit)
  const picked = pickLauncher(session.config.launcher, {
    termProgram: (await $.env.get('TERM_PROGRAM')) ?? '',
    tmux: (await $.env.get('TMUX')) ?? '',
  })
  const how = LAUNCHERS.find(one => one !== 'auto' && one === state.how) ?? picked
  const plan = launchPlan(how === 'auto' ? picked : how, session.cwd)

  try {
    if (state.isOpen) {
      await $.process.run(plan.close(state.handle ?? ''), { timeoutMs: 5000 })
      await update($, lazygit, () => ({ isOpen: false }))

      return
    }

    const ran = await $.process.run(plan.open, { cwd: session.cwd, timeoutMs: 10_000 })

    await update($, lazygit, () =>
      ran.exitCode === 0
        ? { handle: ran.stdout.trim(), how: plan.how, isOpen: true }
        : { error: ran.stderr.trim() || `${plan.how} exited ${ran.exitCode}`, isOpen: false },
    )
  } catch (error) {
    await update($, lazygit, () => ({ error: String(error), isOpen: false }))
  }
}
