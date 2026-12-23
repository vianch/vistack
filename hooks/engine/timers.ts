import { atom, read, update } from 'claude-code'

import { resolveAbsent, settle } from '../lib/monitor-ends'
import { isOpen } from '../lib/monitor-row'
import { isOnStaff } from '../lib/org'
import { syncAwake } from './awake'
import { DEFAULTS } from './defaults'
import { drainAll } from './jobs'
import { reviseMonitors } from './monitors'
import { isDeckVisible } from './pane'
import { enqueueGit, enqueueOnce } from './queue'
import { session } from './session'

import type { EngineInterface as Dollar, Timer } from 'claude-code'

const advisor = atom({ plugin: 'vistack', key: 'advisor' } as const, DEFAULTS.advisor)
const agents = atom({ plugin: 'vistack', key: 'agents' } as const, DEFAULTS.agents)
const deckSettings = atom({ plugin: 'vistack', key: 'settings' } as const, DEFAULTS.deckSettings)
const frame = atom({ plugin: 'vistack', key: 'frame' } as const, DEFAULTS.frame)
const monitors = atom({ plugin: 'vistack', key: 'monitors' } as const, DEFAULTS.monitors)
const tab = atom({ plugin: 'vistack', key: 'tab' } as const, DEFAULTS.tab)

const GIT_POLL_MS = 10_000
const PR_POLL_MS = 60_000
const LIVE_TICK_MS = 300
const IDLE_TICK_MS = 5000
const WATCH_SYNC_MS = 5 * 60_000
let lastSlowTick = 0
let timers: Timer[] = []

async function pollPrs($: Dollar): Promise<void> {
  if (await isDeckVisible($, (await read($, deckSettings)).placement)) {
    enqueueOnce({ kind: 'prs' })
  }
}

async function pollGit($: Dollar): Promise<void> {
  if ((await read($, tab)) === 'changes' && (await isDeckVisible($, (await read($, deckSettings)).placement))) {
    enqueueGit()
  }
}

// CronList runs the person's PreToolUse and PostToolUse settings hooks on every call, so it is
// asked only while the Board shows an open cron, and on Refresh.
async function pollCrons($: Dollar): Promise<void> {
  const isBoardShown = (await read($, tab)) === 'board' && (await isDeckVisible($, (await read($, deckSettings)).placement))

  if (isBoardShown && (await read($, monitors)).some(monitor => monitor.kind === 'cron' && isOpen(monitor))) {
    enqueueOnce({ kind: 'monitor-crons' })
  }
}

// Spinners and connectors move every LIVE_TICK_MS while anything works; otherwise the clocks
// on a visible deck move every IDLE_TICK_MS. Monitors that time ends settle here too, and the
// sleep lock follows the work.
async function tick($: Dollar): Promise<void> {
  const at = await $.clock.now()

  await reviseMonitors($, list => resolveAbsent(settle(list, at), at, session.isFeedLive))
  await syncAwake($, at)

  const prefs = await read($, deckSettings)
  const isBusy =
    session.currentTurnId !== undefined ||
    (await read($, advisor)).isAdvising ||
    (await read($, agents)).some(agent => isOnStaff(agent) && agent.status === 'running') ||
    (await read($, monitors)).some(monitor => monitor.status === 'running')

  if (isBusy && prefs.isAnimated) {
    lastSlowTick = at
    await update($, frame, value => (value + 1) % 1000)

    return
  }
  if (at - lastSlowTick < IDLE_TICK_MS) {
    return
  }
  lastSlowTick = at
  if (await isDeckVisible($, prefs.placement)) {
    await update($, frame, value => (value + 1) % 1000)
  }
}

export const stopTimers = (): void => {
  timers.forEach(timer => timer.cancel())
  timers = []
}

export function startTimers($: Dollar): void {
  stopTimers()
  timers = [
    $.clock.every(250, () => drainAll($)),
    $.clock.every(LIVE_TICK_MS, () => void tick($)),
    $.clock.every(1500, () => enqueueOnce({ kind: 'agents' })),
    $.clock.every(15_000, () => enqueueOnce({ isForced: true, kind: 'usage' })),
    $.clock.every(20_000, () => enqueueOnce({ kind: 'workflow' })),
    $.clock.every(20_000, () => void pollCrons($)),
    $.clock.every(4000, () => enqueueOnce({ kind: 'lazygit-check' })),
    $.clock.every(PR_POLL_MS, () => void pollPrs($)),
    $.clock.every(GIT_POLL_MS, () => void pollGit($)),
    $.clock.every(WATCH_SYNC_MS, () => enqueueOnce({ kind: 'review-watch' })),
  ]
}
