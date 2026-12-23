import { nextCronAt } from './cron'
import { makeMonitor } from './monitor-row'
import { number, record, text } from './read'

import type { MonitorChange, MonitorRelaunch } from '../../types'
import type { MonitorFields } from './monitor-row'

// CronCreate's recurring jobs auto-expire after 7 days.
const CRON_EXPIRY_MS = 7 * 24 * 3_600_000

export const LOOP_DYNAMIC = '<<autonomous-loop-dynamic>>'
const LOOP_CRON = '<<autonomous-loop>>'

const start = (fields: MonitorFields): MonitorChange => ({ change: 'start', monitor: makeMonitor(fields) })

const isSentinel = (prompt: string): boolean => prompt === LOOP_DYNAMIC || prompt === LOOP_CRON

const shellRecipe = (command: string, description: string | undefined): MonitorRelaunch => ({
  input: { command, run_in_background: true, ...(description === undefined ? {} : { description }) },
  tool: 'Bash',
  via: 'tool',
})

const monitorRecipe = (args: Record<string, unknown>, timeoutMs: number): MonitorRelaunch | undefined => {
  const command = text(args.command)
  const ws = record(args.ws)
  const url = text(ws.url)
  const protocols = Array.isArray(ws.protocols) ? { protocols: ws.protocols.filter((one): one is string => typeof one === 'string') } : {}
  const target = command !== undefined ? { command } : url !== undefined ? { ws: { url, ...protocols } } : undefined

  if (target === undefined) {
    return undefined
  }

  return { input: { description: text(args.description) ?? 'monitor', timeout_ms: number(args.timeout_ms) ?? timeoutMs, ...target }, tool: 'Monitor', via: 'tool' }
}

export const promptLabel = (prompt: string): string => {
  if (prompt === LOOP_DYNAMIC) {
    return 'loop wakeup'
  }

  return prompt === LOOP_CRON ? 'autonomous loop' : prompt
}

// What one finished tool call starts or ends; null for calls that touch no long-running work.
// `result` is the call's structured result (`ran.result`), not the hook's whole answer, and
// `agentId` the loop the call ran in, absent on the main loop.
export const fromToolCall = (tool: string, input: unknown, result: unknown, at: number, agentId?: string): MonitorChange | null => {
  const args = record(input)
  const out = record(result)

  switch (tool) {
    case 'Monitor': {
      const id = text(out.taskId)
      const timeoutMs = number(out.timeoutMs) ?? 0

      if (id === undefined) {
        return null
      }

      const relaunch = monitorRecipe(args, timeoutMs)

      return start({
        detail: text(args.command) ?? text(record(args.ws).url) ?? '',
        id,
        kind: 'monitor',
        label: text(args.description) ?? 'monitor',
        source: 'tool',
        startedAt: at,
        status: 'running',
        ...(timeoutMs > 0 && out.persistent !== true ? { deadlineAt: at + timeoutMs } : {}),
        ...(relaunch === undefined ? {} : { relaunch }),
      })
    }
    case 'Bash': {
      // Set for run_in_background, and also for a command the person or a timeout backgrounded.
      const id = text(out.backgroundTaskId)
      const command = text(args.command)

      if (id === undefined) {
        return null
      }

      return start({
        detail: command ?? '',
        id,
        kind: 'shell',
        label: text(args.description) ?? command ?? '',
        source: 'tool',
        startedAt: at,
        status: 'running',
        ...(command === undefined ? {} : { relaunch: shellRecipe(command, text(args.description)) }),
        ...(agentId !== undefined && out.backgroundEndsWithFinalResponse === true ? { ownerAgentId: agentId } : {}),
      })
    }
    case 'Agent': {
      const id = out.status === 'async_launched' ? text(out.agentId) : out.status === 'remote_launched' ? text(out.taskId) : undefined

      if (id === undefined) {
        return null
      }

      return start({
        detail: text(out.sessionUrl) ?? text(args.subagent_type) ?? 'general-purpose',
        id,
        kind: 'agent',
        label: text(args.name) ?? text(args.description) ?? 'agent',
        source: 'tool',
        startedAt: at,
        status: 'running',
        // A remote agent's task id is not an agent the deck can hire again.
        ...(out.status === 'async_launched' ? { relaunch: { agentId: id, via: 'rehire' as const } } : {}),
      })
    }
    case 'Workflow': {
      const id = text(out.taskId)

      if (id === undefined || text(out.error) !== undefined) {
        return null
      }

      return start({
        detail: text(out.summary) ?? text(out.scriptPath) ?? '',
        id,
        kind: 'workflow',
        label: text(out.workflowName) ?? text(args.name) ?? 'workflow',
        source: 'tool',
        startedAt: at,
        status: 'running',
      })
    }
    case 'ScheduleWakeup': {
      if (args.stop === true) {
        return { at, change: 'end-wakeups', endedBy: 'report' }
      }

      const delay = number(args.delaySeconds)
      const nextAt = number(out.scheduledFor) ?? (delay === undefined ? undefined : at + delay * 1000)
      const prompt = text(args.prompt) ?? LOOP_DYNAMIC

      if (nextAt === undefined) {
        return null
      }

      // The result names no id; the fire time is unique per pending wakeup.
      return start({
        detail: text(args.reason) ?? text(args.prompt) ?? '',
        id: `wakeup:${nextAt}`,
        isLoop: true,
        kind: 'wakeup',
        label: promptLabel(prompt),
        nextAt,
        source: 'tool',
        startedAt: at,
        status: 'active',
        // The prompt is the /loop input; a sentinel means the loop had none.
        ...(isSentinel(prompt) ? {} : { relaunch: { args: prompt, via: 'loop' as const } }),
      })
    }
    case 'CronCreate': {
      const id = text(out.id)
      const schedule = text(args.cron)
      const prompt = text(args.prompt)
      const isRecurring = typeof out.recurring === 'boolean' ? out.recurring : args.recurring !== false
      const nextAt = schedule === undefined ? undefined : nextCronAt(schedule, at)

      if (id === undefined) {
        return null
      }

      return start({
        detail: text(out.humanSchedule) ?? schedule ?? '',
        id,
        isRecurring,
        kind: 'cron',
        label: promptLabel(prompt ?? 'cron'),
        source: 'tool',
        startedAt: at,
        status: 'active',
        ...(schedule === undefined ? {} : { schedule }),
        ...(nextAt === undefined ? {} : { nextAt }),
        ...(isRecurring ? { deadlineAt: at + CRON_EXPIRY_MS } : {}),
        ...(schedule === undefined || prompt === undefined
          ? {}
          : { relaunch: { input: { cron: schedule, prompt, recurring: isRecurring }, tool: 'CronCreate' as const, via: 'tool' as const } }),
      })
    }
    case 'CronDelete':
    case 'TaskStop': {
      const id = text(out.task_id) ?? text(out.id) ?? text(args.task_id) ?? text(args.shell_id) ?? text(args.id)

      return id === undefined ? null : { at, change: 'end', endedBy: 'report', id, status: tool === 'CronDelete' ? 'canceled' : 'stopped' }
    }
    default:
      return null
  }
}
