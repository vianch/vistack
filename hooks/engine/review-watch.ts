import { atom, read, update } from 'claude-code'

import { isOpen } from '../lib/monitor-row'
import { carryWatch, isWatchLoop, parseWatchState, planWatch, watchLoopArgs } from '../lib/review-watch'
import { WATCH_OFF_CONFIRM } from '../tabs/board'
import { addComm } from './comms'
import { DEFAULTS, PLUGIN } from './defaults'
import { detach, exists, pluginRoots, readText } from './host'
import { runStopCall, startLoop, syncCrons } from './monitors'
import { enqueue } from './queue'
import { session } from './session'

import type { EngineInterface as Dollar } from 'claude-code'
import type { DeckReviewWatch } from '../../types'

const confirm = atom({ plugin: 'vistack', key: 'confirm' } as const, DEFAULTS.confirm)
const monitors = atom({ plugin: 'vistack', key: 'monitors' } as const, DEFAULTS.monitors)
const reviewWatch = atom({ plugin: 'vistack', key: 'reviewWatch' } as const, DEFAULTS.reviewWatch)

const WATCH_COMMAND = 'review-watch'
const WATCH_SCRIPT = 'skills/review-watch/scripts/watch-state.mjs'
const NO_WATCH_COMMAND = 'command not loaded'
// `watch-state.mjs off` exits 1 while another writer holds the state file's lock.
const OFF_ATTEMPTS = 3
const OFF_RETRY_MS = 2000
let watchScript: string | null = null
// The first arm of a session lists the crons first, in case the loop exists but no row shows it.
let isWatchCronListed = false

export const resetReviewWatch = (): void => {
  watchScript = null
  isWatchCronListed = false
}

// Writes the watch atom only when `revise` changed it, so a quiet read redraws nothing.
async function reviseWatch($: Dollar, revise: (current: DeckReviewWatch | null) => DeckReviewWatch | null): Promise<void> {
  const current = await read($, reviewWatch)

  if (revise(current) !== current) {
    await update($, reviewWatch, revise)
  }
}

const withoutOffPending = (current: DeckReviewWatch | null): DeckReviewWatch | null => {
  if (current?.isOffPending !== true) {
    return current
  }

  const { isOffPending, ...rest } = current

  return rest
}

// skills/review-watch/references/data.md: the directory the script writes and the deck reads.
async function watchDirOf($: Dollar): Promise<string | null> {
  const dir = (await $.env.get('VISTACK_REVIEW_WATCH_DIR')) ?? ''

  if (dir !== '') {
    return dir
  }

  return session.home === undefined ? null : `${session.home}/.vistack/review-watch`
}

async function findWatchCommand($: Dollar): Promise<string | null> {
  const listed = await $.command.list().catch(() => [])
  const found = listed.find(
    one => (one.plugin ?? PLUGIN) === PLUGIN && (one.name === WATCH_COMMAND || one.name.endsWith(`:${WATCH_COMMAND}`)),
  )

  return found?.name ?? null
}

async function findWatchScript($: Dollar): Promise<string | null> {
  for (const root of pluginRoots($)) {
    if (await exists($, `${root}/${WATCH_SCRIPT}`)) {
      return `${root}/${WATCH_SCRIPT}`
    }
  }

  return null
}

async function planReviewWatch($: Dollar, at: number) {
  const plan = async () =>
    planWatch({ isInteractive: session.isInteractive, monitors: await read($, monitors), now: at, remote: session.remote, watch: await read($, reviewWatch) })
  const first = await plan()

  if (!first.arm || isWatchCronListed || (await read($, monitors)).some(isWatchLoop)) {
    return first
  }
  isWatchCronListed = true
  await syncCrons($).catch(() => undefined)

  return plan()
}

// Reads the state file, then retires duplicate watch loops and arms one when no pass is firing.
export async function syncReviewWatch($: Dollar): Promise<void> {
  const at = await $.clock.now()
  const dir = await watchDirOf($)
  const parsed = parseWatchState(dir === null ? null : await readText($, `${dir}/state.json`), at)
  const command = parsed?.enabled === true ? await findWatchCommand($) : null
  const shown = parsed?.enabled === true && command === null && parsed.error === undefined ? { ...parsed, error: NO_WATCH_COMMAND } : parsed

  await reviseWatch($, current => carryWatch(current, shown))

  const plan = await planReviewWatch($, at)

  for (const id of plan.retire) {
    const reason = await runStopCall($, { id, tool: 'CronDelete' })

    if (reason !== null) {
      $.ui.log(`vistack-deck review-watch retire ${id}: ${reason}`, { to: 'debug' })
    }
  }

  const watch = await read($, reviewWatch)
  const args = !plan.arm || command === null || watch === null ? null : watchLoopArgs(command, watch.realm)

  if (args === null) {
    return
  }
  // Set before the queued /loop runs, so a sync in between cannot arm twice.
  await reviseWatch($, current => (current === null ? current : { ...current, armRequestedAt: at }))
  await addComm($, { at, from: 'deck', kind: 'action', text: `review watch armed (${plan.reason})`, to: 'coordinator' })
  detach($, 'review-watch', startLoop($, args))
}

export async function requestWatchOff($: Dollar): Promise<void> {
  await reviseWatch($, current => (current === null || current.isOffPending === true ? current : { ...current, isOffPending: true }))
  enqueue({ kind: 'review-watch-off' })
}

export async function pressWatchOff($: Dollar): Promise<void> {
  if ((await read($, confirm)) !== WATCH_OFF_CONFIRM) {
    await update($, confirm, () => WATCH_OFF_CONFIRM)

    return
  }
  await update($, confirm, () => '')
  await requestWatchOff($)
}

// The script's first stderr line, or null once it exited 0.
async function runWatchOff($: Dollar, path: string, dir: string | null): Promise<string | null> {
  for (let attempt = 1; ; attempt += 1) {
    const ran = await $.process
      .run(['node', path, 'off'], { timeoutMs: 20_000, ...(dir === null ? {} : { env: { VISTACK_REVIEW_WATCH_DIR: dir } }) })
      .catch((error: unknown) => ({ exitCode: -1, stderr: String(error) }))

    if (ran.exitCode === 0) {
      return null
    }
    if (ran.exitCode !== 1 || attempt === OFF_ATTEMPTS) {
      return ran.stderr.trim().split('\n')[0] || `exit ${ran.exitCode}`
    }
    await $.clock.sleep(OFF_RETRY_MS)
  }
}

async function giveUpOff($: Dollar, reason: string, command: string): Promise<void> {
  await reviseWatch($, withoutOffPending)
  $.ui.toast(`Could not turn the review watch off: ${reason}. Run /${command} off.`)
}

async function offByCommand($: Dollar, command: string, failure: string): Promise<void> {
  $.ui.toast(`The review watch's off script failed (${failure}); queued /${command} off.`)
  try {
    await $.command.run({ args: 'off', command })
  } catch (error) {
    await giveUpOff($, `${failure}; /${command} off: ${String(error)}`, command)
  }
}

// The state file's one writer turns the watch off everywhere; this session's loops are deleted too,
// as the skill's own off does.
export async function turnWatchOff($: Dollar): Promise<void> {
  watchScript ??= await findWatchScript($)

  const failure = watchScript === null ? `${WATCH_SCRIPT} not found` : await runWatchOff($, watchScript, await watchDirOf($))

  if (failure === null) {
    await reviseWatch($, withoutOffPending)
    for (const monitor of (await read($, monitors)).filter(one => one.kind === 'cron' && isOpen(one) && isWatchLoop(one))) {
      await runStopCall($, { id: monitor.id, tool: 'CronDelete' })
    }
    await addComm($, { from: 'deck', kind: 'action', text: 'review watch off', to: 'coordinator' })
    $.ui.toast('Review watch is off.')
    enqueue({ kind: 'review-watch' })

    return
  }

  const command = await findWatchCommand($)

  if (command === null) {
    await giveUpOff($, `${failure}; the ${WATCH_COMMAND} command is not loaded`, `${PLUGIN}:${WATCH_COMMAND}`)

    return
  }
  // A command waits until the session is idle; the queue does not.
  detach($, 'review-watch-off', offByCommand($, command, failure))
}
