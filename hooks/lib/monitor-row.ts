import type { DeckMonitor, DeckMonitorEnd, DeckMonitorKind, DeckMonitorStatus, MonitorChange } from '../../types'

export const MONITOR_CAP = 80

const TASK_KINDS: readonly DeckMonitorKind[] = ['monitor', 'shell', 'agent', 'workflow']

const isOpenStatus = (status: DeckMonitorStatus): boolean => status === 'running' || status === 'active'

export const isOpen = (monitor: DeckMonitor): boolean => isOpenStatus(monitor.status)

export const isFinished = (monitor: DeckMonitor): boolean => !isOpen(monitor)

// The end words of task notifications and the agent list.
export const END_STATUS: Readonly<Record<string, DeckMonitorStatus>> = {
  completed: 'done',
  error: 'dead',
  failed: 'dead',
  killed: 'killed',
  stopped: 'stopped',
}

export type MonitorFields = Omit<DeckMonitor, 'canStop' | 'canCancel'>

export const makeMonitor = (fields: MonitorFields): DeckMonitor => ({
  ...fields,
  canCancel: fields.status === 'active' && (fields.kind === 'cron' || (fields.kind === 'wakeup' && fields.isLoop === true)),
  canStop: fields.status === 'running' && TASK_KINDS.includes(fields.kind),
})

export const ended = (monitor: DeckMonitor, status: DeckMonitorStatus, at: number, endedBy: DeckMonitorEnd): DeckMonitor =>
  makeMonitor({ ...monitor, endedAt: at, endedBy, status })

export const endedFields = (status: DeckMonitorStatus, at: number): Pick<MonitorFields, 'endedAt' | 'endedBy'> =>
  isOpenStatus(status) ? {} : { endedAt: at, endedBy: 'report' }

export const withNote = (detail: string, note: string): string => (detail === '' ? note : `${detail} · ${note}`)

// Finished rows go oldest first once the list passes the cap; open rows always stay.
const capped = (list: readonly DeckMonitor[], cap: number): DeckMonitor[] => {
  const finished = list.filter(isFinished)

  if (list.length <= cap || finished.length === 0) {
    return [...list]
  }

  const room = Math.max(0, cap - (list.length - finished.length))
  const kept = new Set(
    [...finished]
      .sort((left, right) => (right.endedAt ?? right.startedAt) - (left.endedAt ?? left.startedAt))
      .slice(0, room)
      .map(monitor => monitor.id),
  )

  return list.filter(monitor => !isFinished(monitor) || kept.has(monitor.id))
}

const isSameRow = (left: DeckMonitor, right: DeckMonitor): boolean =>
  ([...Object.keys(left), ...Object.keys(right)] as (keyof DeckMonitor)[]).every(key => left[key] === right[key])

// Upsert by id. A row that ended stays ended (a late report never revives it), except a run
// monitor, whose state file may restart it. The first sighting's start time and the recipe
// recorded at start are kept. A row nothing changed stays the same object, so reviseMonitors
// writes nothing.
export const mergeMonitors = (list: readonly DeckMonitor[], incoming: readonly DeckMonitor[], cap = MONITOR_CAP): DeckMonitor[] => {
  const byId = new Map(list.map(monitor => [monitor.id, monitor]))

  for (const monitor of incoming) {
    const before = byId.get(monitor.id)

    if (before === undefined) {
      byId.set(monitor.id, monitor)
    } else if (!isFinished(before) || before.kind === 'run-monitor') {
      const { endedAt: _endedAt, endedBy: _endedBy, ...kept } = before
      const merged = makeMonitor({
        ...kept,
        ...monitor,
        source: before.source,
        startedAt: Math.min(before.startedAt, monitor.startedAt),
        ...(before.isLoop === true ? { isLoop: true } : {}),
        ...(before.relaunch === undefined ? {} : { relaunch: before.relaunch }),
      })

      byId.set(monitor.id, isSameRow(before, merged) ? before : merged)
    }
  }

  return capped([...byId.values()], cap)
}

export const applyChange = (list: readonly DeckMonitor[], change: MonitorChange, cap = MONITOR_CAP): DeckMonitor[] => {
  switch (change.change) {
    case 'start': {
      const { monitor } = change
      // A dynamic /loop holds one pending wakeup: scheduling the next means the last one fired.
      const before =
        monitor.kind === 'wakeup'
          ? list.map(one => (one.kind === 'wakeup' && one.source === 'tool' && isOpen(one) ? ended(one, 'done', monitor.startedAt, 'clock') : one))
          : list

      return mergeMonitors(before, [monitor], cap)
    }
    case 'end':
      return list.map(monitor => (monitor.id === change.id && isOpen(monitor) ? ended(monitor, change.status, change.at, change.endedBy) : monitor))
    case 'end-wakeups':
      return list.map(monitor => (monitor.kind === 'wakeup' && isOpen(monitor) ? ended(monitor, 'canceled', change.at, change.endedBy) : monitor))
  }
}
