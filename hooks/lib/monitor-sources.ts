import { nextCronAt } from './cron'
import { LOOP_DYNAMIC, promptLabel } from './monitor-calls'
import { FIRE_GRACE_MS } from './monitor-ends'
import { END_STATUS, MONITOR_CAP, ended, endedFields, isFinished, isOpen, makeMonitor, mergeMonitors, withNote } from './monitor-row'
import { isWorking } from './org'

import type { CronJob, DeckAgent, DeckMonitor, DeckMonitorStatus, DeckRun } from '../../types'

const ENDED_WITH_AGENT = 'ended with its agent'

const isLoopPrompt = (prompt: string): boolean => prompt === LOOP_DYNAMIC || /^\/loop\b/.test(prompt)

const fromCron = (cron: CronJob, list: readonly DeckMonitor[], at: number): DeckMonitor[] => {
  const isRecurring = cron.recurring !== false
  const nextAt = nextCronAt(cron.cron, at)
  const known = list.find(monitor => monitor.id === cron.id)

  if (known === undefined && !isRecurring) {
    // A ScheduleWakeup result names no id, so its pending wakeup shows up here under a cron id
    // of its own: fold it into the wakeup the tool call already recorded.
    const twin = list.find(
      monitor =>
        monitor.kind === 'wakeup' &&
        monitor.source === 'tool' &&
        isOpen(monitor) &&
        (nextAt === undefined || monitor.nextAt === undefined || Math.abs(monitor.nextAt - nextAt) <= FIRE_GRACE_MS),
    )

    if (twin !== undefined) {
      return []
    }
  }

  const kind = known?.kind ?? (!isRecurring && isLoopPrompt(cron.prompt) ? 'wakeup' : 'cron')

  return [
    makeMonitor({
      detail: cron.humanSchedule ?? cron.cron,
      id: cron.id,
      isRecurring,
      kind,
      label: promptLabel(cron.prompt || 'cron'),
      schedule: cron.cron,
      source: 'cron-list',
      startedAt: at,
      status: 'active',
      ...(kind === 'wakeup' ? { isLoop: true } : {}),
      ...(nextAt === undefined ? {} : { nextAt }),
    }),
  ]
}

// Rows `covers` names that are still open but missing from `incoming` have fired, expired or been
// deleted: done, since nothing reports their end.
const reconcile = (
  list: readonly DeckMonitor[],
  incoming: readonly DeckMonitor[],
  covers: (monitor: DeckMonitor) => boolean,
  at: number,
  cap: number,
): DeckMonitor[] => {
  const seen = new Set(incoming.map(monitor => monitor.id))
  const retired = list.map(monitor => (covers(monitor) && isOpen(monitor) && !seen.has(monitor.id) ? ended(monitor, 'done', at, 'absence') : monitor))

  return mergeMonitors(retired, incoming, cap)
}

// A CronList answer: the whole set of CronCreate jobs. Wakeups are left alone; whether CronList
// lists them is not documented.
export const fromCronList = (list: readonly DeckMonitor[], jobs: readonly CronJob[], at: number, cap = MONITOR_CAP): DeckMonitor[] => {
  const incoming = jobs.flatMap(job => fromCron(job, list, at))

  return reconcile(list, incoming, monitor => monitor.kind === 'cron', at, cap)
}

const RUN_STATUS: Readonly<Record<string, DeckMonitorStatus>> = {
  active: 'active',
  complete: 'done',
  completed: 'done',
  done: 'done',
  error: 'dead',
  failed: 'dead',
  finished: 'done',
  paused: 'stopped',
  running: 'running',
  stopped: 'stopped',
}

// viStack run monitors from the state files (`monitor.status`). The file is only a claim: the
// live mechanism is the run's /loop wakeup or cron, listed on its own row.
export const fromRuns = (list: readonly DeckMonitor[], runs: readonly DeckRun[], at: number, cap = MONITOR_CAP): DeckMonitor[] => {
  const incoming = runs.flatMap(run => {
    if (run.monitor === undefined) {
      return []
    }

    const id = `run:${run.root}/${run.slug}`
    const status = RUN_STATUS[run.monitor.toLowerCase()] ?? 'active'
    const known = list.find(monitor => monitor.id === id)
    const isSameEnd = known !== undefined && isFinished(known) && known.rawStatus === run.monitor

    return [
      makeMonitor({
        detail: [run.playbook, run.monitor, run.objective].filter(part => part !== undefined && part !== '').join(' · '),
        id,
        kind: 'run-monitor',
        label: `${run.slug} monitor`,
        rawStatus: run.monitor,
        source: 'state-file',
        startedAt: at,
        status,
        ...endedFields(status, isSameEnd ? (known.endedAt ?? at) : at),
      }),
    ]
  })

  return reconcile(list, incoming, monitor => monitor.kind === 'run-monitor', at, cap)
}

// Background agents end when the agent list says they did, and so does work a synchronous subagent
// owned, which the engine ends with that agent's final response.
export const fromAgents = (list: readonly DeckMonitor[], agents: readonly DeckAgent[], at: number): DeckMonitor[] =>
  list.map(monitor => {
    const watched = monitor.kind === 'agent' ? monitor.id : monitor.ownerAgentId
    const agent = watched === undefined || !isOpen(monitor) ? undefined : agents.find(one => one.agentId === watched)

    if (agent === undefined || isWorking(agent)) {
      return monitor
    }
    if (monitor.kind === 'agent') {
      return { ...ended(monitor, END_STATUS[agent.status] ?? 'done', agent.endedAt ?? at, 'report'), rawStatus: agent.status }
    }

    // The agent's end says nothing of how the command itself went.
    return { ...ended(monitor, 'done', agent.endedAt ?? at, 'report'), detail: withNote(monitor.detail, ENDED_WITH_AGENT) }
  })
