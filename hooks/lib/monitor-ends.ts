import { nextCronAt } from './cron'
import { END_STATUS, ended, isOpen, withNote } from './monitor-row'
import { text } from './read'

import type { DeckMonitor, MonitorEndNote } from '../../types'

// A wakeup or a one-shot cron is taken as fired this long after its time.
export const FIRE_GRACE_MS = 2 * 60_000
// A task that should have ended waits this long for its end report, which reaches the session on
// its next turn.
export const ABSENT_GRACE_MS = 2 * 60_000
export const NO_END_REPORT = 'no end report seen'
const NO_END_SUFFIX = ` · ${NO_END_REPORT}`

// A notification row's `task`, the engine's UserMessageTask by shape.
type NotifiedTask = {
  id?: string | undefined
  status?: string | undefined
  type?: string | undefined
  toolUseId?: string | undefined
  durationMs?: number | undefined
}

const NOTE_BLOCK = /<task-notification>([\s\S]*?)<\/task-notification>/g
const NOTE_TASK_ID = /<task-id>([^<]*)<\/task-id>/
const NOTE_STATUS = /<status>([^<]*)<\/status>/

// The end reports in a user message's `<task-notification>` blocks. A block with no `<status>` is a
// Monitor's stream event, not an end; an assistant message only quotes one.
export const taskNotesFrom = (messages: readonly { role: string; text: string }[]): MonitorEndNote[] =>
  messages.flatMap(message =>
    message.role !== 'user'
      ? []
      : [...message.text.matchAll(NOTE_BLOCK)].flatMap(match => {
          const block = match[1] ?? ''
          const taskId = text(NOTE_TASK_ID.exec(block)?.[1]?.trim())
          const status = text(NOTE_STATUS.exec(block)?.[1]?.trim())

          return taskId === undefined || status === undefined ? [] : [{ status, taskId }]
        }),
  )

// The same end report from a notification row's structured `task` (a UserMessage's `props.task`).
export const noteFromTask = (task: NotifiedTask): MonitorEndNote | null => {
  const taskId = text(task.id)
  const status = text(task.status)

  return taskId === undefined || status === undefined ? null : { status, taskId }
}

const withoutNoEndReport = (detail: string): string => {
  if (detail === NO_END_REPORT) {
    return ''
  }

  return detail.endsWith(NO_END_SUFFIX) ? detail.slice(0, -NO_END_SUFFIX.length) : detail
}

// End reports settle an open row or one that ended by absence; a row something else ended keeps
// its end. A word the deck does not know is left for absence to settle. The last report wins.
export const fromTaskNotifications = (list: readonly DeckMonitor[], notes: readonly MonitorEndNote[], at: number): DeckMonitor[] => {
  const byId = new Map(notes.flatMap(note => (END_STATUS[note.status] === undefined ? [] : [[note.taskId, note] as const])))

  return list.map(monitor => {
    const note = byId.get(monitor.id)
    const status = note === undefined ? undefined : END_STATUS[note.status]

    if (note === undefined || status === undefined || !(isOpen(monitor) || monitor.endedBy === 'absence')) {
      return monitor
    }

    return {
      ...ended(monitor, status, monitor.endedAt ?? at, 'report'),
      detail: withoutNoEndReport(monitor.detail),
      rawStatus: note.status,
    }
  })
}

// A running Monitor whose deadline passed the grace ago has ended. Dead once this session's end
// reports are known to arrive, since its own never did; until then done, saying no report was seen.
// A task with no deadline runs until a report comes; no timeout is assumed.
export const resolveAbsent = (list: readonly DeckMonitor[], now: number, isFeedLive: boolean): DeckMonitor[] =>
  list.map(monitor => {
    const since = monitor.status === 'running' ? monitor.deadlineAt : undefined

    if (since === undefined || now - since < ABSENT_GRACE_MS) {
      return monitor
    }
    if (isFeedLive) {
      return ended(monitor, 'dead', since, 'absence')
    }

    return {
      ...ended(monitor, 'done', since, 'absence'),
      detail: withNote(monitor.detail, NO_END_REPORT),
    }
  })

// Time passing: wakeups and one-shot crons past their fire time are done, and recurring crons move
// to their next fire. A watch past its deadline is resolveAbsent's.
export const settle = (list: readonly DeckMonitor[], now: number): DeckMonitor[] =>
  list.map(monitor => {
    if (monitor.status === 'active' && monitor.nextAt !== undefined && now > monitor.nextAt + FIRE_GRACE_MS) {
      if (monitor.isRecurring === true && monitor.schedule !== undefined && (monitor.deadlineAt === undefined || now < monitor.deadlineAt)) {
        const nextAt = nextCronAt(monitor.schedule, now)

        return nextAt === undefined ? ended(monitor, 'done', now, 'clock') : { ...monitor, nextAt }
      }

      return ended(monitor, 'done', monitor.isRecurring === true ? now : monitor.nextAt, 'clock')
    }

    return monitor
  })
