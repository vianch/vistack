import { atom, read, update } from 'claude-code'

import { isOpen } from '../lib/monitor-row'
import { isWatchLoop } from '../lib/review-watch'
import { DEFAULTS } from './defaults'
import { enqueue } from './queue'
import { requestWatchOff } from './review-watch'

import type { EngineInterface as Dollar } from 'claude-code'
import type { AgentAction } from '../tabs/agents'
import type { LoopDraft, MonitorAction } from '../tabs/monitors'
import type { Job } from './queue'

const asking = atom({ plugin: 'vistack', key: 'asking' } as const, DEFAULTS.asking)
const confirm = atom({ plugin: 'vistack', key: 'confirm' } as const, DEFAULTS.confirm)
const folds = atom({ plugin: 'vistack', key: 'folds' } as const, DEFAULTS.folds)
const loopInterval = atom({ plugin: 'vistack', key: 'loopInterval' } as const, DEFAULTS.loopInterval)
const loopPrompt = atom({ plugin: 'vistack', key: 'loopPrompt' } as const, DEFAULTS.loopPrompt)
const monitors = atom({ plugin: 'vistack', key: 'monitors' } as const, DEFAULTS.monitors)
const selected = atom({ plugin: 'vistack', key: 'selected' } as const, DEFAULTS.selected)

export const FOLDS_KEY = 'deckFolds'

// Kill, fire, reload and stop take a second press of the same key.
const CONFIRMED: readonly AgentAction[] = ['kill', 'fire', 'reload', 'stop']

export async function toggleFold($: Dollar, id: string): Promise<void> {
  const current = await read($, folds)
  const next = { ...current, [id]: current[id] !== true }

  await update($, folds, () => next)
  await $.store.set(FOLDS_KEY, next).catch((error: unknown) => $.ui.log(`vistack-deck folds: ${String(error)}`, { to: 'debug' }))
}

export async function saveLoopDraft($: Dollar, draft: LoopDraft): Promise<void> {
  await update($, loopInterval, () => draft.interval)
  await update($, loopPrompt, () => draft.prompt)
}

export async function createLoop($: Dollar, args: string): Promise<void> {
  await update($, loopPrompt, () => '')
  enqueue({ args, kind: 'loop-create' })
}

export async function selectParty($: Dollar, party: string): Promise<void> {
  await update($, confirm, () => '')
  await update($, asking, () => '')
  await update($, selected, current => (current === party ? '' : party))
}

const jobFor = (action: AgentAction, party: string): Job | null => {
  switch (action) {
    case 'kill':
      return { agentId: party, kind: 'kill' }
    case 'fire':
      return { agentId: party, kind: 'fire' }
    case 'hire':
      return { agentId: party, isReload: false, kind: 'hire' }
    case 'reload':
      return { agentId: party, isReload: true, kind: 'hire' }
    case 'stop':
      return { kind: 'stop-turn' }
    case 'ask':
      return null
  }
}

export async function actOn($: Dollar, action: AgentAction, party: string): Promise<void> {
  const wanted = `${action}:${party}`

  if (action === 'ask') {
    await update($, confirm, () => '')
    await update($, asking, current => (current === party ? '' : party))

    return
  }
  if (CONFIRMED.includes(action) && (await read($, confirm)) !== wanted) {
    await update($, confirm, () => wanted)

    return
  }
  await update($, confirm, () => '')

  const job = jobFor(action, party)

  if (job !== null) {
    enqueue(job)
  }
}

// Stop, Cancel, Stop all and Relaunch take a second press of the same key, as the agent actions do.
// Stopping the review watch's loop by hand turns the watch off, so the deck does not arm it again.
export async function actOnMonitor($: Dollar, action: MonitorAction, id: string): Promise<void> {
  const wanted = `${action}:${id}`

  if ((await read($, confirm)) !== wanted) {
    await update($, confirm, () => wanted)

    return
  }
  await update($, confirm, () => '')
  if (action === 'relaunch') {
    enqueue({ id, kind: 'monitor-relaunch' })

    return
  }

  const list = await read($, monitors)
  const isWatchStopped = list.some(monitor => isOpen(monitor) && isWatchLoop(monitor) && (action === 'stop-all' || monitor.id === id))
  const isWakeup = list.some(monitor => monitor.id === id && monitor.kind === 'wakeup')

  enqueue(action === 'stop-all' ? { kind: 'monitor-stop-all' } : { id, kind: isWakeup ? 'wakeup-stop' : 'monitor-stop' })
  if (isWatchStopped) {
    await requestWatchOff($)
  }
}

export async function askParty($: Dollar, party: string, text: string): Promise<void> {
  await update($, asking, () => '')
  if (text.trim() === '') {
    return
  }
  if (party === 'coordinator') {
    enqueue({ kind: 'draft', text })
  } else if (party === 'advisor') {
    enqueue({ kind: 'draft', text: `Consult the advisor: ${text}` })
  } else {
    enqueue({ agentId: party, kind: 'ask-agent', text })
  }
}
