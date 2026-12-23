// Long-running work in flight: background shells, Monitor watches, background agents and
// workflows, /loop wakeups, session crons, and viStack run monitors. Pure; hooks/engine/monitors.ts
// feeds the sources in.
import { isFinished } from './monitor-row'
import { isWorking } from './org'

import type { DeckAgent, DeckMonitor, DeckMonitorStatus, MonitorChange, MonitorSummary, StopCall, StopPlan } from '../../types'

export const LONG_RUNNING_MS = 10 * 60_000
// Work scheduled this soon still counts as work, so a /loop between wakeups keeps the machine up.
export const SOON_MS = 30 * 60_000

export const isLongRunning = (monitor: DeckMonitor, now: number, thresholdMs = LONG_RUNNING_MS): boolean =>
  monitor.status === 'running' && now - monitor.startedAt >= thresholdMs

const RANK: Readonly<Record<DeckMonitorStatus, number>> = { active: 1, canceled: 2, dead: 2, done: 2, killed: 2, running: 0, stopped: 2 }

// Running work first, the longest-running on top; then active by next fire; then ended, newest first.
export const sortMonitors = (list: readonly DeckMonitor[]): DeckMonitor[] =>
  [...list].sort((left, right) => {
    const byRank = RANK[left.status] - RANK[right.status]

    if (byRank !== 0) {
      return byRank
    }
    if (left.status === 'running') {
      return left.startedAt - right.startedAt
    }
    if (left.status === 'active') {
      return (left.nextAt ?? Number.MAX_SAFE_INTEGER) - (right.nextAt ?? Number.MAX_SAFE_INTEGER)
    }

    return (right.endedAt ?? right.startedAt) - (left.endedAt ?? left.startedAt)
  })

export const summary = (list: readonly DeckMonitor[], now: number): MonitorSummary => {
  const counts: Record<DeckMonitorStatus, number> = { active: 0, canceled: 0, dead: 0, done: 0, killed: 0, running: 0, stopped: 0 }
  let longest: DeckMonitor | undefined

  for (const monitor of list) {
    counts[monitor.status] += 1
    if (monitor.status === 'running' && (longest === undefined || monitor.startedAt < longest.startedAt)) {
      longest = monitor
    }
  }

  return {
    ...counts,
    longRunning: list.filter(monitor => isLongRunning(monitor, now)).length,
    ...(longest === undefined ? {} : { longest }),
  }
}

// Whether the session has work in flight: a turn, a live agent, a running monitor, or something
// scheduled within SOON_MS. Run-monitor rows are claims from a file, so they never count.
export const isSessionWorking = (input: {
  monitors: readonly DeckMonitor[]
  agents: readonly DeckAgent[]
  isTurnRunning: boolean
  now: number
}): boolean =>
  input.isTurnRunning ||
  input.agents.some(isWorking) ||
  input.monitors.some(
    monitor =>
      monitor.kind !== 'run-monitor' &&
      (monitor.status === 'running' || (monitor.status === 'active' && monitor.nextAt !== undefined && monitor.nextAt - input.now <= SOON_MS)),
  )

// The tool call that stops or cancels a row, or why there is none.
export const stopCall = (monitor: DeckMonitor): StopPlan => {
  if (isFinished(monitor)) {
    return { isAllowed: false, reason: `already ${monitor.status}` }
  }
  if (monitor.kind === 'run-monitor') {
    return { isAllowed: false, reason: "the run's monitor is its /loop: cancel that wakeup or cron" }
  }
  if (monitor.kind === 'cron') {
    return { call: { id: monitor.id, tool: 'CronDelete' }, isAllowed: true, verb: 'cancel' }
  }
  if (monitor.kind === 'wakeup') {
    return monitor.isLoop === true
      ? { call: { stop: true, tool: 'ScheduleWakeup' }, isAllowed: true, verb: 'cancel' }
      : { isAllowed: false, reason: 'not a /loop wakeup, so ScheduleWakeup cannot cancel it' }
  }

  return { call: { task_id: monitor.id, tool: 'TaskStop' }, isAllowed: true, verb: 'stop' }
}

// The change a successful stop call makes. The deck's own tool calls skip its tool.call hook, so
// the stop job applies this itself.
export const stoppedBy = (call: StopCall, at: number): MonitorChange => {
  switch (call.tool) {
    case 'TaskStop':
      return { at, change: 'end', endedBy: 'deck', id: call.task_id, status: 'stopped' }
    case 'CronDelete':
      return { at, change: 'end', endedBy: 'deck', id: call.id, status: 'canceled' }
    case 'ScheduleWakeup':
      return { at, change: 'end-wakeups', endedBy: 'deck' }
  }
}

// One call per distinct target for "stop all": every loop wakeup shares one ScheduleWakeup stop.
export const stopAllCalls = (list: readonly DeckMonitor[]): StopCall[] => {
  const calls = new Map<string, StopCall>()

  for (const monitor of list) {
    const plan = stopCall(monitor)

    if (plan.isAllowed) {
      calls.set(JSON.stringify(plan.call), plan.call)
    }
  }

  return [...calls.values()]
}
