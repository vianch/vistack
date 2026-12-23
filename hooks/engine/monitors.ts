import { atom, read, update } from 'claude-code'

import { fromToolCall } from '../lib/monitor-calls'
import { fromTaskNotifications, taskNotesFrom } from '../lib/monitor-ends'
import { applyChange } from '../lib/monitor-row'
import { fromAgents, fromCronList } from '../lib/monitor-sources'
import { stopAllCalls, stopCall, stoppedBy } from '../lib/monitors'
import { relaunchPlan } from '../lib/relaunch'
import { DEFAULTS } from './defaults'
import { enqueue } from './queue'
import { session } from './session'

import type { EngineInterface as Dollar } from 'claude-code'
import type { RelaunchCall } from '../lib/relaunch'
import type { DeckMonitor, MonitorEndNote, StopCall } from '../../types'

const agents = atom({ plugin: 'vistack', key: 'agents' } as const, DEFAULTS.agents)
const monitors = atom({ plugin: 'vistack', key: 'monitors' } as const, DEFAULTS.monitors)

type ToolRecipe = Extract<RelaunchCall, { via: 'tool' }>

const isSameList = (before: readonly DeckMonitor[], after: readonly DeckMonitor[]): boolean =>
  before.length === after.length && after.every((monitor, index) => monitor === before[index])

// Writes the monitors only when `revise` changed a row, so a quiet tick redraws nothing.
export async function reviseMonitors($: Dollar, revise: (list: readonly DeckMonitor[]) => DeckMonitor[]): Promise<void> {
  const list = await read($, monitors)

  if (!isSameList(list, revise(list))) {
    await update($, monitors, revise)
  }
}

export const takeNotes = (notes: MonitorEndNote[]): void => {
  if (notes.length === 0) {
    return
  }
  session.isFeedLive = true
  enqueue({ kind: 'monitor-notes', notes })
}

export async function applyNotes($: Dollar, notes: readonly MonitorEndNote[]): Promise<void> {
  const at = await $.clock.now()

  await reviseMonitors($, list => fromTaskNotifications(list, notes, at))
}

export async function scanMonitorNotes($: Dollar): Promise<void> {
  const notes = taskNotesFrom(await $.session.messages())

  if (notes.length > 0) {
    await applyNotes($, notes)
  }
}

export async function syncCrons($: Dollar): Promise<void> {
  const ran = await $.tool.call({ tool: 'CronList' })
  const listed = ran.deny === undefined && ran.isError !== true ? ran.result.jobs : undefined

  if (!Array.isArray(listed)) {
    $.ui.log(`vistack-deck CronList: ${ran.deny ?? ran.text ?? 'no jobs listed'}`, { to: 'debug' })

    return
  }

  const at = await $.clock.now()

  await reviseMonitors($, list => fromCronList(list, listed, at))
}

export async function syncAgentMonitors($: Dollar): Promise<void> {
  const agentList = await read($, agents)
  const at = await $.clock.now()

  await reviseMonitors($, list => fromAgents(list, agentList, at))
}

// Applies the end itself, as the deck's own tool calls skip its tool.call hook. The reason the
// call refused, or null once it ran.
export async function runStopCall($: Dollar, call: StopCall): Promise<string | null> {
  try {
    const ran = await $.tool.call(call)

    if (ran.deny !== undefined) {
      return ran.deny
    }
    if (ran.isError === true) {
      return ran.text ?? `${call.tool} failed`
    }
  } catch (error) {
    return String(error)
  }

  const change = stoppedBy(call, await $.clock.now())

  await reviseMonitors($, list => applyChange(list, change))

  return null
}

export async function stopMonitor($: Dollar, id: string): Promise<void> {
  const monitor = (await read($, monitors)).find(one => one.id === id)

  if (monitor === undefined) {
    return
  }

  const plan = stopCall(monitor)

  if (!plan.isAllowed) {
    $.ui.toast(`Cannot stop ${monitor.label}: ${plan.reason}.`)

    return
  }

  const reason = await runStopCall($, plan.call)

  $.ui.toast(
    reason === null
      ? `${plan.verb === 'stop' ? 'Stopped' : 'Canceled'} ${monitor.label}.`
      : `Could not ${plan.verb} ${monitor.label}: ${reason}`,
  )
}

export async function stopAllMonitors($: Dollar): Promise<void> {
  const calls = stopAllCalls(await read($, monitors))
  const refusals: string[] = []

  for (const call of calls) {
    const reason = await runStopCall($, call)

    if (reason !== null) {
      refusals.push(`${call.tool}: ${reason}`)
    }
  }
  $.ui.toast(
    refusals.length === 0
      ? `Stopped or canceled ${calls.length}.`
      : `${refusals.length} of ${calls.length} refused. ${refusals.join('; ')}`,
  )
}

export async function startLoop($: Dollar, args: string): Promise<void> {
  session.pendingLoop = { args, at: await $.clock.now() }
  $.ui.toast(`Queued /loop ${args}.`)
  try {
    await $.command.run({ args, command: 'loop' })
  } catch (error) {
    if (session.pendingLoop?.args === args && session.pendingLoop.turnId === undefined) {
      session.pendingLoop = null
    }
    $.ui.toast(`Could not start /loop ${args}: ${String(error)}`)
  }
}

function callRecipe($: Dollar, call: ToolRecipe) {
  switch (call.tool) {
    case 'Bash':
      return $.tool.call({ ...call.input, tool: 'Bash' })
    case 'Monitor':
      return $.tool.call({ ...call.input, tool: 'Monitor' })
    case 'CronCreate':
      return $.tool.call({ ...call.input, tool: 'CronCreate' })
  }
}

// Queues the new row itself, as runStopCall applies its end. The reason the call refused, or null
// once it ran.
async function runRecipe($: Dollar, call: ToolRecipe): Promise<string | null> {
  try {
    const ran = await callRecipe($, call)

    if (ran.deny !== undefined) {
      return ran.deny
    }
    if (ran.isError === true) {
      return ran.text ?? `${call.tool} failed`
    }

    const change = fromToolCall(call.tool, call.input, ran.result, await $.clock.now())

    if (change !== null) {
      enqueue({ change, kind: 'monitor-change' })
    }

    return null
  } catch (error) {
    return String(error)
  }
}

export async function relaunchMonitor($: Dollar, id: string): Promise<void> {
  const monitor = (await read($, monitors)).find(one => one.id === id)

  if (monitor === undefined) {
    return
  }

  const plan = relaunchPlan(monitor)

  if (!plan.isAllowed) {
    $.ui.toast(`Cannot relaunch ${monitor.label}: ${plan.reason}.`)

    return
  }

  const { call } = plan

  switch (call.via) {
    case 'rehire':
      enqueue({ agentId: call.agentId, isReload: false, kind: 'hire' })

      return
    case 'command':
      return startLoop($, call.args)
    case 'tool': {
      const reason = await runRecipe($, call)

      $.ui.toast(reason === null ? `Relaunched ${monitor.label}.` : `Could not relaunch ${monitor.label}: ${reason}`)
    }
  }
}
