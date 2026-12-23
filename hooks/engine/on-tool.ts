import { atom, update } from 'claude-code'

import { isGitChange } from '../lib/git'
import { isForkCall, isForkSwitch } from '../lib/jev'
import { editDelta, finishTool, mergeEdit, startTool, toolDetail } from '../lib/ledger'
import { fromToolCall } from '../lib/monitor-calls'
import { ADVISOR_TOOL, reviewPostOf } from '../lib/org'
import { field } from '../lib/read'
import { createdTask, recordSkill, withTask } from '../lib/session-lists'
import { isPrChange } from '../lib/workflow'
import { endConsult, startConsult } from './advisor'
import { addComm, noteReview, tail } from './comms'
import { DEFAULTS, PLUGIN } from './defaults'
import { exists } from './host'
import { enqueue, enqueueGit, enqueueOnce } from './queue'
import { session } from './session'

import type { EngineInterface as Dollar, EventResult } from 'claude-code'
import type { ArgOf, NextOf } from './events'

const edits = atom({ plugin: 'vistack', key: 'edits' } as const, DEFAULTS.edits)
const skills = atom({ plugin: 'vistack', key: 'skills' } as const, DEFAULTS.skills)
const todos = atom({ plugin: 'vistack', key: 'todos' } as const, DEFAULTS.todos)
const tools = atom({ plugin: 'vistack', key: 'tools' } as const, DEFAULTS.tools)

export async function onToolCall($: Dollar, e: ArgOf<'tool.call'>, next: NextOf<'tool.call'>): Promise<EventResult<'tool.call'>> {
  // The deck's own calls are not the coordinator's work; the job that made one applies it.
  if (next.origin.plugin === PLUGIN) {
    return next(e)
  }

  const tool = String(e.tool)
  const id = e.tool_use_id
  const startedAt = await $.clock.now()
  const delta = editDelta(tool, e)
  const isNew = delta !== null && tool === 'Write' ? !(await exists($, delta.path)) : false
  const turnId = e.agentId === undefined ? session.currentTurnId : undefined
  const detail = toolDetail(tool, e)
  const isConsult = ADVISOR_TOOL.test(tool)

  await update($, tools, list =>
    startTool(list, {
      detail,
      id,
      startedAt,
      status: 'running',
      tool,
      ...(e.agentId === undefined ? {} : { agentId: e.agentId }),
      ...(turnId === undefined ? {} : { turnId }),
    }),
  )
  if (isConsult) {
    await startConsult($, { at: startedAt, id, ...(turnId === undefined ? {} : { turnId }) })
  }
  if (tool === 'AskUserQuestion' && e.agentId === undefined) {
    await addComm($, { at: startedAt, from: 'coordinator', kind: 'question', text: tail(detail || 'a question'), to: 'user' })
  }

  const ran = await next(e)
  const endedAt = await $.clock.now()
  const isError = ran.deny !== undefined || ran.isError === true

  await update($, tools, list => finishTool(list, id, endedAt, isError))
  if (isConsult) {
    const advice = isError ? '' : (ran.text ?? '')

    await endConsult($, id, endedAt, advice === '' ? {} : { advice })
  }
  if (isError) {
    return ran
  }

  const change = fromToolCall(tool, e, ran.result, endedAt, e.agentId)

  // Queued behind any CronList answer still being applied, so that answer cannot retire it.
  if (change !== null) {
    enqueue({ change, kind: 'monitor-change' })
  }
  if (delta !== null) {
    await update($, edits, list => mergeEdit(list, delta, endedAt, isNew))
    enqueue({ kind: 'workflow' })
    enqueueGit()
  }
  if (tool === 'Bash') {
    const command = String(field(e, 'command') ?? '')
    const post = reviewPostOf(command)

    if (isForkSwitch(command) || isForkCall(command)) {
      enqueueOnce({ kind: 'fork-status' })
    }
    if (isGitChange(command)) {
      enqueueGit()
    }
    if (post !== null) {
      await noteReview($, post, e.agentId ?? 'coordinator')
    } else if (isPrChange(command)) {
      enqueue({ kind: 'prs' })
    }
  }
  if (tool === 'TodoWrite') {
    const list = field(e, 'todos')

    if (Array.isArray(list)) {
      await update($, todos, current => [
        ...current.filter(todo => !todo.id.startsWith('todo-')),
        ...list.map((todo, index) => ({
          content: String(field(todo, 'content') ?? ''),
          id: `todo-${index}`,
          status: String(field(todo, 'status') ?? 'pending'),
        })),
      ])
    }
  }
  if (tool === 'Skill') {
    const skill = field(e, 'skill')

    if (typeof skill === 'string' && skill !== '') {
      await update($, skills, list => recordSkill(list, { at: endedAt, skill, ...(e.agentId === undefined ? {} : { agentId: e.agentId }) }))
    }
  }
  if (tool === 'TaskCreate') {
    const task = createdTask(e, ran.result)

    if (task !== null) {
      await update($, todos, list => withTask(list, task))
    }
  }
  if (tool === 'TaskUpdate') {
    const taskId = String(field(e, 'taskId') ?? '')
    const status = field(e, 'status')

    if (typeof status === 'string') {
      await update($, todos, current =>
        status === 'deleted'
          ? current.filter(todo => todo.id !== taskId)
          : current.map(todo => (todo.id === taskId ? { ...todo, status } : todo)),
      )
    }
  }

  return ran
}
